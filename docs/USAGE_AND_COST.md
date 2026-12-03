# Usage and cost accounting

ULTRON separates quota accounting from money estimates.

## Usage

`core/routing.py` persists daily request counts and provider-reported token
vectors in the local state directory. Gemini Live and opted-in OpenAI-compatible
streaming providers can report token usage. Providers that do not return usage
are marked unpriced for cost purposes; ULTRON does not estimate token counts.

## Configure model prices

Copy `config/model_pricing.example.json` to
`config/model_pricing.json`. Add only rates verified against the provider's
official pricing page. The exact key is `provider-name/model-id`, matching the
configured provider label and model identifier. Each rate requires:

- `input_per_million`: price per 1,000,000 input tokens.
- `output_per_million`: price per 1,000,000 output tokens.
- `source`: official pricing URL or other auditable source.
- `effective_date`: date the rate was checked, in YYYY-MM-DD format.

Set `currency` to the billing currency's three-letter ISO code. Set
`daily_cap` to the daily spend threshold in that currency, or `null` to
disable cap warnings. A value of `0` is a zero-spend cap: the first positive
priced request emits the configured warning and the 100% cap event. Positive
caps are stored to six decimal places of the currency; a positive value below
that precision disables pricing rather than silently becoming a zero cap.
`warning_percent` defaults to 80.

No prices ship by default. A model without an exact configured rate is recorded
as **unpriced**, not as free. The meter estimates from generic input/output token
counts. The current schema does not model modality-specific audio/image rates,
cached-token discounts, taxes, or provider-specific surcharges. For providers
that bill by modality (including Gemini Live audio), a generic rate is only a
rough blended estimate and must be reconciled against the provider invoice.
Treat the result as an estimate, not an invoice.

## Storage and privacy

Daily totals and per-model token/cost aggregates are stored locally. Prompts,
responses, API keys and raw provider payloads are never written to the cost
ledger. Currency changes create a separate daily bucket rather than combining
different currencies.

## Current implementation boundary

The cost meter is integrated with the routed pipeline providers and Gemini Live.
OpenAI-compatible streaming providers must opt in to usage reporting with
`include_usage: true` in their provider configuration; unsupported endpoints
should leave it disabled. Gemini Live uses its final UsageMetadata. Thinking
tokens are included in the billable output vector and retained as a separate raw
unit. A missing provider usage event is never replaced with a guessed token count.

The configured warning threshold and 100% cap event are each emitted once per
day. The shared engine session receives a short spoken notice and the HUD log
shows the same event. This is a warning, not a hard spending stop: provider
billing can differ from estimates, and unpriced requests are excluded from the
estimated total and counted separately. Pricing configuration is loaded when
the meter is first initialized; restart ULTRON after editing the pricing file.

The feature remains subject to hosted Linux/Windows verification before merge
and a later owner-machine check of actual spoken output and provider billing
against a provider invoice.
