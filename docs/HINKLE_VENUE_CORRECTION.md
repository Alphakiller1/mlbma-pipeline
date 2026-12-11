Hinkle Fieldhouse conditions correction (December 11, 2026)

The ESPN NBA Cup scoreboard identifies Hinkle Fieldhouse with indoor=false. Butler Athletics documents its enclosed basketball arena at https://butlersports.com/facilities/hinkle-fieldhouse/1. The weather adapter overrides this one verified venue, suppresses outdoor forecasts, and returns the venue source. Other outdoor, retractable and unknown venues keep their existing handling.

Validation: game-weather regression suite, including the real fixture and an erroneous outdoor flag.

NBA Cup scoreboard records can also be empty. For scheduled games with a matching event and pairing, the slate publisher fills an omitted record from complete same-season observed box-score form. Mismatched seasons and incomplete totals are rejected.
