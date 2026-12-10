# Profile Usage Rules

1. **Truthfulness only:** Never invent dates, job titles, employers, qualifications, budgets, team sizes, metrics, or skills that are not confirmed in `profile/`, the base CV, or `form_answers.json`.
2. **One canonical home:** Reusable form fields belong in `form_answers.json`; reusable career narratives and metrics belong in `profile/`; individual STAR stories belong in `profile/star/` via `star_examples.py add`.
3. **No gap-admitting disclaimers:** Never write self-disqualifying sentences ("I have not worked in...", "I do not have experience with...", "I lack...") in documents or free-text form answers. Flag unsupported requirements to the candidate instead.
4. **Keep indexed:** After editing any file in `profile/`, re-index OpenClaw memory search so future applications retrieve the updated facts.
