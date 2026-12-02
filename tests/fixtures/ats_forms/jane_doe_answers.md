# Form answers - Example Corp, Data Engineer (acceptance fixture)

Placeholder candidate Jane Doe. Resolved answers for every field of
`greenhouse_application.html` and `lever_application.html`, used by the manual browser
check described in the /apply Step 7 spec and pinned by `tests/test_ats_form_fixtures.py`.
Upload files are throwaway placeholders created in a temp directory for the check.

## Greenhouse (`greenhouse_application.html`)

| Field | Answer | Source |
|---|---|---|
| First Name (`first_name`) | Jane | candidate_profile.json: name |
| Last Name (`last_name`) | Doe | candidate_profile.json: name |
| Email (`email`) | jane.doe@example.com | candidate_profile.json: email |
| Phone (`phone`) | +1 555 0100 | candidate_profile.json: phone |
| Resume/CV (`resume`) | JaneDoe_CV_ExampleCorp.pdf | /apply Step 5f export |
| Cover Letter (`cover_letter`) | JaneDoe_CoverLetter_ExampleCorp.pdf | /apply Step 5f export |
| LinkedIn Profile (`question_30111001`) | https://www.linkedin.com/in/jane-doe-example | CLAUDE.md Candidate Profile |
| Are you legally authorized to work in the country of this role? (`question_30111002`) | Yes | user, this conversation |

## Lever (`lever_application.html`)

| Field | Answer | Source |
|---|---|---|
| Resume/CV (`resume`) | JaneDoe_CV_ExampleCorp.pdf | /apply Step 5f export |
| Full name (`name`) | Jane Doe | candidate_profile.json: name |
| Email (`email`) | jane.doe@example.com | candidate_profile.json: email |
| Phone (`phone`) | +1 555 0100 | candidate_profile.json: phone |
| Current location (`location`) | Remote | candidate_profile.json: location |
| Current company (`org`) | Example Analytics | 01-candidate-profile.md: experience |
| LinkedIn URL (`urls[LinkedIn]`) | https://www.linkedin.com/in/jane-doe-example | CLAUDE.md Candidate Profile |
| GitHub URL (`urls[Github]`) | https://github.com/jane-doe-example | CLAUDE.md Candidate Profile |
| Years of experience with Python (`cards[8f2c1a6e-4b7d-4e2a-9c3f-1d5e6a7b8c9d][field0]`) | 5 | 01-candidate-profile.md: skills |
| Gender (`eeo[gender]`) | Decline to self-identify | user, this conversation (voluntary self-identification, never inferred) |
