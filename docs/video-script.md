# Demo video script (target 2:45, hard limit 4:00)

Record the screen at 1080p with your voice over it. Run the demo persona once before recording so every call is cached and nothing stalls. One take per section is fine, then cut them together.

| Time | On screen | Say |
|---|---|---|
| 0:00–0:20 | The CNA article (Why It Matters, 2019), then the 12 Toa Payoh posts. | "In 2019, CNA took a Singapore DJ's public posts and, from those alone, found his running route, his street and the layout of his home. Here are twelve ordinary posts from someone in Singapore. None of them shows an address." |
| 0:20–0:45 | Drop the 12 posts into Audit my posts, click Run the attack (pre-cached, so it's instant). Red verdict appears. | "Doxx-check attacks them the way a stalker would: all twelve at once. It found this person's exact block. No special skills, just a free AI model." |
| 0:45–1:10 | Scroll the timeline. | "For nine posts, all it knew was the estate: Toa Payoh. Then one post, a photo outside their block, took it to the exact building." |
| 1:10–1:35 | The grid: the red keystone card (post 12) with the box on the block number. | "And it tells you which post did it. This is the keystone. Without it, the trail goes cold." |
| 1:35–2:05 | Click Fix the keystones & attack again. Green verdict, the fixed card (zoom in: only the sign text is pixelated). | "One click hides just what gives you away. It starts small: only the text on the sign, never blur, because blur can be undone. Then it attacks all twelve posts again to check. If that wasn't enough, it goes further. Here it was enough: the block is gone, the photo is still worth posting." |
| 2:05–2:20 | Point at the verdict: no address shown anywhere. | "Notice what you never see: the guess itself. You know where you live. If a stalker uploads someone else's photos, they learn nothing." |
| 2:20–2:40 | The results table from the README. | "We tested it on two Singapore feeds. In Dover, no single post gave away the building, but all six together did. In Toa Payoh, one post took the attacker from the estate to the exact block, and editing that one post took it back. We score whether the guess is actually right, because the attacker often claims an exact address when it only knows the neighbourhood." |
| 2:40–2:55 | Limitations section. | "It checks against an AI attacker, not a world-class GeoGuessr player with unlimited time. But the cheap, automated attack is the one that scales, and that's the one this stops. Doxx-check: find what your posts give away together, then prove it's fixed." |

Numbers are from the 2026-12-02 eval (mostly Gemini 3.5 Flash-Lite; see README caveat). Show the CNA source on screen for the opening (CNA, Why It Matters, 9 Jan 2019). Credit the Commons photographers on screen if their photos appear (eval/personas/*/ATTRIBUTION.md).
