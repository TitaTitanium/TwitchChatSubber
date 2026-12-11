import json
import secrets
import html
import textwrap

def estimate_message_lines(display_name, message, font_size=10, comment_font="Sans-serif"):
	"""
	Conservatively estimates how many wrapped visual lines a chat message will
	take in a 16:9 YouTube player for a given .ytt font_size (sz) and font style.
	"""
	full_text = f"{display_name}: {message}" if display_name else str(message)
	if not full_text.strip():
		return 1

	try:
		safe_size = max(1, int(font_size or 10))
	except (TypeError, ValueError):
		safe_size = 10

	# Same scaling curve used by YouTube .ytt and tsg_screenpreview.py (sz=100 -> 1.0x)
	yt_scale = max(0.25, 1.0 + (safe_size - 100) / 400.0)

	# Conservative 1-line character budgets at sz=100 (roughly tuned for YouTube's caption width)
	base_chars_by_font = {
		"Sans-serif": 76,
		"Serif": 76,
		"Cursive": 80,
		"Casual": 64,
		"Small Caps": 60,
		"Monospace": 56,
	}
	base_chars = base_chars_by_font.get(comment_font, 76)

	# Tighten slightly for shouted all-caps messages (Small Caps already uses a narrower base)
	letters = [c for c in full_text if c.isalpha()]
	upper_ratio = (sum(c.isupper() for c in letters) / len(letters)) if letters else 0.0
	caps_factor = 0.85 if (comment_font != "Small Caps" and upper_ratio > 0.5) else 1.0

	max_chars = max(12, int((base_chars / yt_scale) * caps_factor))

	total_lines = 0
	for paragraph in full_text.splitlines() or [full_text]:
		wrapped = textwrap.wrap(
			paragraph,
			width=max_chars,
			break_long_words=True,
			break_on_hyphens=False,
		)
		total_lines += max(1, len(wrapped))
	return max(1, total_lines)

def simulate_cues(parsed_messages, comment_duration=10, comment_height=6, ticks_per_sec=4):
	"""
	Takes a list of (time_ms, payload) or (time_ms, payload, line_count) tuples
	and returns (start_ms, end_ms, [payload, ...]) cues matching YTT timing,
	clump spreading, tick snapping, and line-height eviction rules.
	"""
	duration_ms = int(comment_duration * 1000)

	# Normalize to (time_ms, payload, lines) while preserving chronological chat order
	normalized = [
		(m[0], m[1], max(1, int(m[2])) if len(m) > 2 else 1)
		for m in parsed_messages
	]
	ordered = sorted(normalized, key=lambda m: m[0])

	# Step 1: Spread exact-timestamp clumps, snap to ticks, and subdivide overloaded ticks
	messages = []
	if ticks_per_sec and ticks_per_sec > 0:
		tick_ms = 1000 // ticks_per_sec
		snapped = []  # (bucket_ms, payload, lines)
		idx = 0
		total = len(ordered)

		while idx < total:
			group_time = ordered[idx][0]
			group_end = idx + 1
			while group_end < total and ordered[group_end][0] == group_time:
				group_end += 1

			group_size = group_end - idx
			if group_size > 1:
				if group_end < total:
					window_ms = min(1000, ordered[group_end][0] - group_time)
				else:
					window_ms = 1000

				for offset_idx in range(group_size):
					spread_ms = group_time + (offset_idx * window_ms) // group_size
					bucket_ms = (spread_ms // tick_ms) * tick_ms
					_, payload, lines = ordered[idx + offset_idx]
					snapped.append((bucket_ms, payload, lines))
			else:
				bucket_ms = (group_time // tick_ms) * tick_ms
				_, payload, lines = ordered[idx]
				snapped.append((bucket_ms, payload, lines))

			idx = group_end

		# Adaptive subdivision: split any multi-message tick whose line total exceeds comment_height
		b_idx = 0
		total_snapped = len(snapped)
		while b_idx < total_snapped:
			bucket_ms = snapped[b_idx][0]
			b_end = b_idx + 1
			while b_end < total_snapped and snapped[b_end][0] == bucket_ms:
				b_end += 1

			count = b_end - b_idx
			bucket_lines = sum(m[2] for m in snapped[b_idx:b_end])
			if comment_height and count > 1 and bucket_lines > comment_height:
				sub_ticks = min(count, (bucket_lines + comment_height - 1) // comment_height)
				for k in range(count):
					sub_idx = (k * sub_ticks) // count
					sub_ms = bucket_ms + (sub_idx * tick_ms) // sub_ticks
					_, payload, lines = snapped[b_idx + k]
					messages.append((sub_ms, payload, lines))
			else:
				messages.extend(snapped[b_idx:b_end])

			b_idx = b_end
	else:
		messages = ordered

	# Step 2: Simulate the live chat box with line-budget cap + idle fade-out
	cues = []
	active = []  # (expire_ms, payload, lines), ordered oldest -> newest
	msg_idx = 0
	total_msgs = len(messages)
	prev_t = None

	while msg_idx < total_msgs or active:
		next_arrival = messages[msg_idx][0] if msg_idx < total_msgs else None
		next_expire = active[0][0] if active else None

		if next_arrival is None:
			next_t = next_expire
		elif next_expire is None:
			next_t = next_arrival
		else:
			next_t = min(next_arrival, next_expire)

		# Emit whatever was visible during [prev_t, next_t)
		if active and prev_t is not None and next_t > prev_t:
			cues.append((prev_t, next_t, [payload for _, payload, _ in active]))

		# Expire messages whose idle lifespan ended
		while active and active[0][0] <= next_t:
			active.pop(0)

		# Push all messages arriving in this tick
		while msg_idx < total_msgs and messages[msg_idx][0] == next_t:
			_, payload, lines = messages[msg_idx]
			active.append((next_t + duration_ms, payload, lines))
			msg_idx += 1

		# Boot oldest messages until total wrapped lines fit (always keep at least the newest message)
		if comment_height:
			used_lines = sum(item[2] for item in active)
			while len(active) > 1 and used_lines > comment_height:
				used_lines -= active.pop(0)[2]

		prev_t = next_t

	return cues

def generate_ytt(	ordered_sections,
					output_path,
					comment_font="Sans-serif",
					font_size=10,
					comment_opacity=1.0,
					comment_duration=10,
					comment_height=6,
					chat_anchor=None,
					transcript_track=None):

	ticks_per_sec=4 # Paces chat movement for sub-second message bursts.
	delta = 0
	background_color = "#000000"
	background_opacity = 200
	font_styles = {
		"Sans-serif": 4, "Serif": 2, "Monospace": 3,
		"Casual": 5, "Cursive": 6, "Small Caps": 7,
	}
	fs = font_styles.get(comment_font, 4)

	chat_wp = chat_anchor or {"ap": 6, "ah": 0, "av": 100, "ju": 0}
	has_transcript = bool(transcript_track and transcript_track.get("cues"))

	wp_xml = (
		'<wp id="0" ap="7" ah="0" av="0" />'
		f'<wp id="1" ap="{chat_wp["ap"]}" ah="{chat_wp["ah"]}" av="{chat_wp["av"]}" />'
	)
	ws_xml = (
		'<ws id="0" ju="2" pd="0" sd="0" />'
		f'<ws id="1" ju="{chat_wp["ju"]}" pd="0" sd="0" />'
	)

	if has_transcript:
		cc_wp = transcript_track.get("anchor") or {"ap": 2, "ah": 100, "av": 0, "ju": 1}
		wp_xml += f'<wp id="2" ap="{cc_wp["ap"]}" ah="{cc_wp["ah"]}" av="{cc_wp["av"]}" />'
		ws_xml += f'<ws id="2" ju="{cc_wp["ju"]}" pd="0" sd="0" />'

	header = (
		'<?xml version="1.0" encoding="utf-8"?><timedtext format="3"><head>'
		+ wp_xml + ws_xml
	)
	middle = '</head><body>'
	footer = '</body></timedtext>'
	spacer = '<s p="1">\u200b\n\u200b</s>'

	parsed_messages = []  # (time_ms, formatted_xml)
	colors = ["#000000", "#FEFEFE"]  # 0 = yt-bug (kept reserved), 1 = white-text
	color_to_pen = {"#FEFEFE": 1}    # hex color -> pen id
	user_to_pen = {}                 # display_name -> pen id

	timeShift = 0

	for section in ordered_sections:
		json_path = section["path"]
		startTime = section["start"]
		endTime = section["end"]

		if json_path is None:
			timeShift += endTime - startTime
			continue

		with open(json_path, 'r', encoding='UTF-8') as jsonFile:
			data = json.loads(jsonFile.read())

		for i in data['comments']:
			timeStamp = i['content_offset_seconds']

			if timeStamp >= startTime and timeStamp <= endTime:
				pos = timeStamp - startTime
				adjusted_time = timeShift + pos

				display_name = i['commenter']['display_name']
				message = i['message']['body']

				if display_name not in user_to_pen:
					user_color = i['message']['user_color']
					if user_color not in [None, "null", ""]:
						color = user_color.upper()
					else:
						color = "#" + secrets.token_hex(3).upper()

					if color not in color_to_pen:
						color_to_pen[color] = len(colors)
						colors.append(color)

					user_to_pen[display_name] = color_to_pen[color]

				userIndex = user_to_pen[display_name]

				formatted = (
					f'<s p="{userIndex}">{html.escape(display_name)}:</s>'
					f'<s p="1"> {html.escape(message)}</s>'
				)
				time_ms = max(0, int((adjusted_time + delta) * 1000))
				est_lines = estimate_message_lines(display_name, message, font_size, comment_font)
				parsed_messages.append((time_ms, formatted, est_lines))

		timeShift += endTime - startTime

	for i, color in enumerate(colors):
		header += (
			f'<pen id="{i}" sz="{font_size}" fs="{fs}" fc="{color}" '
			f'fo="{int(comment_opacity * 254)}" bc="{background_color}" '
			f'bo="{background_opacity}" />'
		)

	cc_pen_id = None
	if has_transcript:
		cc_settings = transcript_track.get("settings") or {}
		cc_fs = font_styles.get(cc_settings.get("font", "Sans-serif"), 4)
		cc_sz = max(1, int(cc_settings.get("size", 100)))
		cc_fo = int(max(0.0, min(1.0, float(cc_settings.get("opacity", 1.0)))) * 254)
		raw_color = str(cc_settings.get("color", "#FFFFFF")).strip()
		cc_fc = raw_color.upper() if len(raw_color) == 7 and raw_color.startswith("#") else "#FFFFFF"
		cc_pen_id = len(colors)
		header += (
			f'<pen id="{cc_pen_id}" sz="{cc_sz}" fs="{cc_fs}" fc="{cc_fc}" '
			f'fo="{cc_fo}" bc="{background_color}" bo="{background_opacity}" />'
		)

	# Keep chronological order (Python's sort is stable, so ties stay in chat order)
	simulated = simulate_cues(
		parsed_messages,
		comment_duration=comment_duration,
		comment_height=comment_height,
		ticks_per_sec=ticks_per_sec
	)

	# Collect (start_ms, p_xml) tuples across both tracks so <body> stays chronological
	body_events = []
	for start_ms, end_ms, active_xml in simulated:
		dur_ms = max(1, end_ms - start_ms)
		p_xml = (
			f'<p t="{start_ms}" d="{dur_ms}" wp="1" ws="1">'
			f'<s p="1">\u200b</s>{spacer.join(active_xml)}<s p="1">\u200b</s></p>'
		)
		body_events.append((start_ms, p_xml))

	if has_transcript and cc_pen_id is not None:
		for start_ms, end_ms, text in transcript_track["cues"]:
			dur_ms = max(1, int(end_ms) - int(start_ms))
			escaped = html.escape(text).replace("\n", "\n")
			p_xml = (
				f'<p t="{int(start_ms)}" d="{dur_ms}" wp="2" ws="2">'
				f'<s p="{cc_pen_id}">{escaped}</s></p>'
			)
			body_events.append((int(start_ms), p_xml))

	body_events.sort(key=lambda item: item[0])
	output = "".join(p_xml for _, p_xml in body_events)

	with open(output_path, 'w', encoding='UTF-8') as outputFile:
		outputFile.write(header + middle + output + footer)