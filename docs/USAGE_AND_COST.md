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
disable cap warnings. `warning_percent` defaults to 80.

No prices ship by default. A model without an exact configured rate is recorded
as **unpriced**, not as free. The meter estimates from input/output token counts;
it does not include taxes, discounts, cached-token pricing, audio/image billing,
or provider-specific surcharges unless those are explicitly represented by
the configured rate model. Treat the result as an estimate, not an invoice.

## Storage and privacy

Daily totals and per-model token/cost aggregates are stored locally. Prompts,
responses, API keys and raw provider payloads are never written to the cost
ledger. Currency changes create a separate daily bucket rather than combining
different currencies.

## Current implementation boundary

The cost calculation engine and persistence tests are being added in the
`feat/model-cost-meter` branch. It is not yet connected to every provider or
the spoken warning path. Do not treat it as operational until that integration
and hosted verification are complete.
