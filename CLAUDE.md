# Working agreements

Adapted from Simon Willison's notes on using LLMs for code.

## Verify by running
- Never call something done until you have seen it run. Run the real entry point end to end, not just unit tests or a read-through.
- If it can't be run in this environment, say so plainly and say what was not verified.

## Prototype first, then build to spec
- For anything with open questions or a risky dependency, build a small throwaway prototype of the risky part first and show it before building the full thing.
- Once the approach is chosen, build to explicit specs: signatures, error behavior, named libraries. Ask me if the spec is ambiguous.
- Prefer a simple working version, then iterate to the sophisticated one.

## Libraries and APIs
- Your training data may be stale. For any recent or fast-changing library, API, or model ID, read the current docs or an example before writing code against it.
- Prefer boring, widely used libraries for anything that isn't the project's core idea.

## Context and getting stuck
- If a thread has gone muddy or you're looping on the same failure, say so and propose a fresh approach instead of pushing on.
- If a task needs deep domain knowledge I clearly have and you don't, flag it early so I can take over.

## Understand before changing
- When touching unfamiliar code or an unfamiliar API, summarize how it works first.
