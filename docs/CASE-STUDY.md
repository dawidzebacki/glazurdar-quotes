# Case study: a quoting assistant that is not allowed to do arithmetic

## The problem

A one-man tiling and finishing business gets two or three inquiries a month, mostly through a marketplace
form and e-mail. Each needs a priced offer. The contractor was writing quotes with a general chatbot. The
offers looked professional, and had arithmetic errors: sections that did not add up, a document with three
different totals. Clients check sums.

The time saved by a tool is small at that volume. The value is different: no forgotten items, no wrong sums,
assumptions written down, the same structure every time.

## Decisions

1. **The model does language, code does numbers.** The model reads messy text and returns structure. All
   quantities and prices come from deterministic code. A guard compares every amount in model-written prose
   with what the pricing code produced.
2. **Assumption first.** Missing information is a normal case, not an error. The rule engine adds an explicit
   assumption (for example "no information on pipes: chasing and hiding pipes included") and the quote lists
   it. The client corrects the assumption, not a mystery number.
3. **A human approves everything.** There is no code path that sends anything to a client. Output is a draft.
4. **Privacy before intelligence.** Personal data is redacted before any model call. Town and district stay,
   because the district is a real signal (type of building, travel, market rates). Streets, names, phones and
   e-mails never reach a prompt, a trace or a log. Tests cover each of those paths.
5. **The internal profile never shows.** The tool proposes a pricing profile from signals in the inquiry. It is
   an internal label. The client-facing output never mentions it.
6. **Models are swappable.** A tiny provider interface. A local 8B model for development, a hosted model for
   production. Prompts are versioned files, and a released prompt version is never edited.

## How it is tested

- Pure domain code (geometry, assumptions, pricing, materials) has unit tests before any model work.
- Property-based tests on pricing: the total equals the sum of the lines for any generated job.
- A 20-case synthetic eval suite, with recorded model answers replayed in CI.
- Hard CI gates: sum integrity, PII redaction, valid catalog codes. Quality gates are reported, not enforced.

## What went wrong (on purpose, in the open)

- **Hand-built reference case missed the target.** I rebuilt a real accepted quote by hand as structured input
  and priced it with the engine. It came out about 12% above the accepted price, against a 10% target. I did not
  tune the rates to hit the target. The gap turned into questions about modifiers and rounding.
- **Small local models are not enough on their own.** On the first comparison, an 8B local model produced
  valid-looking extractions that the validator rejected or that the number guard flagged. The guard did its
  job. That is the case for keeping arithmetic out of the model.
- **A newer prompt was worse.** One prompt revision removed the guard violations but degraded everything else,
  so the previous version stayed the default. The result was written down next to the prompt.

## What is still open

- A real-model comparison run (small local model, mid-size and large hosted models) on all cases.
- A public intake form, which needs a different privacy posture than the contractor's own tool.
- Rate research: a separate graph that proposes rate changes, which a human approves one by one.

## What I would tell another builder

Put the model where language is the problem and keep it away from anything a pocket calculator does better.
Write down every assumption you make on someone's behalf. Make the "human approves" step a property of the
system, not a promise.
