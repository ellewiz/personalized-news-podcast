# Design guidelines

Applies to every UI or design change in this repo, including the generated web player (`podcast/web_player.py`, `docs/index.html`).

Source: "LLM UI Smells & How to Avoid Them" (https://gist.github.com/birep/bb865b2799d3f86d55fde62d7911afbb). This section is a condensed paraphrase, not a copy. Re-read the gist if a case is unclear.

## Core rule

Every visual choice must be motivated: it orients the user, communicates state, or reduces friction. If a choice only exists to show that the designer knew how to make it, delete it.

## Smells to avoid

1. **Decorative eyebrows.** No small monospace or all-caps labels above headings that add no information.
2. **Context leakage.** No prompt or implementation details in user-facing copy, headers, or labels. Users should never read text that describes how or why the page was built.
3. **Fake telemetry.** No pulsing badges, "live" dots, or status indicators that aren't wired to real state.
4. **Purple/aurora monoculture.** No default purple-blue gradients or glow effects. Pick colors for this product and use them with restraint.
5. **Fingernail and nested cards.** No tiny cards, and no cards inside cards. Use spacing, alignment, and dividers before adding a container.
6. **Emoji and icon over-decoration.** Icons only where they carry meaning or speed up scanning. No emoji as bullets or headings.
7. **Performative copy.** Write plain, specific text that says what the thing does. No hype, slogans, or marketing voice in a tool UI.
8. **The "tasteful AI" trap.** Swapping one set of tropes for a subtler set is still a trope. Check each element against the core rule instead of against a list of known clichés.

## Checklist before finishing any UI change

- Motivation: can I say what each element does for the user?
- Eyebrows: any label that only decorates? Remove it.
- Telemetry: is every indicator backed by real data?
- Leakage: does any copy talk about the build, the prompt, or the process?
- Copy voice: plain and specific, no pitch?
- Containers: any card that could be whitespace?
- Iconography: does each icon or emoji earn its place?
