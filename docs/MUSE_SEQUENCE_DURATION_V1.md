# Muse sequence duration planning (V1)

## Distinct timing levels
- A shot is an authored camera/action unit, 1–10 seconds in the existing Flow V3.1 planning schema.
- A narrative scene may contain many shots. In the legacy flat episodes[].scenes[] array, optional sceneGroupId identifies shots belonging to the same narrative scene. Different sceneGroupId values, TIME_JUMP, LOCATION_JUMP or productionBreak=true start a new sequence.
- A Muse sequence is an ordered candidate video containing multiple shots, with selectable planning cap AUTO (60), 10, 30, 60 or custom integer 10–60 seconds. The cap is not an assertion of provider-supported exact durations.
- An episode may contain many sequences. Optional episodes[].targetDurationSeconds (or exportSettings.episodeDurationSeconds as a project default) is a target, not an instruction to trim or pad media.

## Backward compatibility
Existing Flow V3.1 JSON is unchanged. Preserve source prompt, dialogue, shot duration and order. When sceneGroupId is missing, contiguous grouping is only a candidate and requires editorial confirmation. Do not cross episode boundaries. No automatic creative rewrite, forced 10-second shot, or shortening dialogue.

## Timing review
For speech, flag shots when an approximate 2.5 whitespace-delimited words/second plus one second of reaction/action exceeds the shot duration. This is a rough screening estimate, not ASR, lip-sync verification or universal speaking speed. Compare each episode's planned total to the explicit target when provided. Do not fabricate a target or silently change the story.

## Production gate
The user reports Muse AI can assemble 30- and 60-second videos natively. The installed SDK handoff for the existing single-shot pilot accepts durations 5, 6, 8, 10; a native multi-shot request contract has not been verified. All sequence plans are non-dispatchable and multi-shot groups remain MULTISHOT_CONTRACT_UNVERIFIED. The existing single-shot LIVE pilot remains unchanged. No provider endpoint guesses, repeat sends, fake long-duration success or local concatenation labeled as Muse-native assembly.

## Example
A 90-second episode consisting of nine 10-second shots in one sceneGroupId:
- AUTO / cap 60: 60 + 30
- cap 30: 30 + 30 + 30
- cap 10: 9 x 10
- custom cap 45: 40 + 40 + 10

A different sceneGroupId or a location/time jump can create shorter groups. The actual duration of a group is the sum of its shots. Final resolution remains native 720p; optional export upscale is a distinct local derivative.

## UI
Open web/muse_movie_factory.html, ADD JSON, then Thời lượng Muse or Lập hàng đợi. Choose a cap, review each episode, and export MUSE_PRODUCTION_PLAN.json including sequencePlan. The exported plan is not a submission manifest.
