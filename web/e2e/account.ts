// The account the journey signs in with (decision record 32). The test
// stack's own database is given it before the API starts
// (api/tests/e2e/prepare.py, through playwright.config.ts); nothing else
// ever has it.
export const ACCOUNT = {
  email: "learner@example.com",
  password: "correct horse battery staple",
};
