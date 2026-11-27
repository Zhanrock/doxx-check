# Demo video script (target 2:45, hard limit 4:00)

Record the screen at 1080p with your voice over it. Run the demo photo once before recording so every call is cached and nothing stalls. Speak plainly; one take per section is fine, then cut them together.

| Time | On screen | Say |
|---|---|---|
| 0:00–0:15 | A normal-looking photo of you at a void deck or bus stop. | "This looks like a harmless photo. Let's see what a stranger can get from it." |
| 0:15–0:35 | Upload it. The red attacker card fills in: street-level guess, list of clues. | "An AI attacker reads the block number, the parcel label and the bus stop, and gets my street. It also found the GPS stored in the file. That took ten seconds." |
| 0:35–0:55 | Split screen: the same photo with the sign blurred, attacker still reads it (run the eval's blur case on this photo, or show the eval table row). | "The usual advice is to blur it. Blur doesn't work: models read blurred text, and blurred faces can be re-identified. So Doxx-check never blurs." |
| 0:55–1:35 | Scroll the leak list. Hover two items to highlight their boxes. Untick the landmark. | "Doxx-check uses two models. One lists everything that gives me away, with the reason. A second one plays the attacker. Anything the attacker uses that the first one missed gets added. I keep the landmark, because that's the point of the photo." |
| 1:35–2:05 | Click Redact & verify. Show the rounds list: "still readable, so pixelated harder". | "Then it does what no other tool does: it attacks its own output. Here the attacker could still make out part of the block number, so that region got pixelated harder, and it attacked again until it found nothing." |
| 2:05–2:20 | Result page: green verdict, before/after attacker cards. | "Before: street level. After: country level, and only from the landmark I chose to keep. Metadata is gone too." |
| 2:20–2:40 | The eval table from `eval/results/results.md`. | "On N of my own photos with planted leaks, Doxx-check found X% of them, versus Y% for just asking the same model, and Z% for friends given 30 seconds a photo. After blur the attacker still used hidden clues in A photos. After Doxx-check, B." |
| 2:40–2:55 | Limitations slide or README section. | "It still misses some tiny reflections, and the attacker shares blind spots with the detector, so a stronger attacker model is the next step. Doxx-check: hide what gives you away, then prove it's hidden." |

Fill in X, Y, Z, A and B from the eval. If a number is unflattering, say it anyway. Judges reward honest limits.
