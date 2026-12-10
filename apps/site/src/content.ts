/* All landing-page copy and data in one place (M-01–M-12, UI/UX Design Pack).
 *
 * SAMPLE_DATA: figures, agency names and quotes below are PLACEHOLDERS for layout.
 * While true, every build shows a visible "sample figures" notice. Set to false only
 * when each value is replaced with real, consented data (Design Pack, handoff note).
 */
export const SAMPLE_DATA = true;

export const APP_URL = "https://app.attestra.dev";
export const VERIFY_URL = "https://verify.attestra.dev";

export const nav = [
  { label: "How it works", href: "#how" },
  { label: "For agencies", href: "#agencies" },
  { label: "Verify", href: "#verify" },
  { label: "Pricing", href: "#pricing" },
  { label: "Docs", href: "https://docs.attestra.dev" },
];

export const hero = {
  eyebrow: "Independent verification for AI-built software",
  title: ["Ship AI-built apps", "your clients can", "trust."],
  lead: "Seven agents audit every repository, prove each bug with a failing test, fix it, and hand it to a human expert to sign. Your client gets a certificate they can check.",
  primary: "Audit a repo free",
  secondary: "See a sample report",
  trust: ["GitHub · GitLab · Bitbucket", "Read-only access · code deleted after every audit"],
};

export const trust = {
  label: "Trusted by agencies building for clients in 23 countries",
  logos: [
    { name: "northwind.", style: "sans" },
    { name: "Kitebase", style: "serif" },
    { name: "TANNERY", style: "mono" },
    { name: "oakline", style: "sans" },
    { name: "Lumen Labs", style: "serif-italic" },
    { name: "medly+", style: "sans" },
  ],
  stats: [
    { value: 412, suffix: "", label: "agencies verified" },
    { value: 38900, suffix: "", label: "issues found" },
    { value: 96.1, suffix: "%", label: "fixes proven by tests", decimals: 1 },
    { value: 14, suffix: " min", label: "median audit" },
  ],
};

export const problem = {
  eyebrow: "The problem",
  title: ["AI writes the code.", "Nobody checks it."],
  body: "AI coding tools ship features in hours. They also ship the same mistakes, at scale: keys left in config files, missing permission checks, payment logic without a single test. Your client assumes someone looked.",
  stats: [
    { value: "4 in 10", title: "AI-built repos had a secret committed", source: "Attestra audits, 2026" },
    { value: "1 in 4", title: "had an endpoint missing an ownership check", source: "Broken access control · OWASP A01" },
    { value: "71%", title: "of payment flows had no tests", source: "Most common reliability gap" },
  ],
};

export const agents = [
  { n: "01", name: "Cartographer", verb: "maps", example: "412 files · 41 routes · 2 payment flows" },
  { n: "02", name: "Security", verb: "finds", example: "Stripe key in config/.env.example:3" },
  { n: "03", name: "Reliability", verb: "finds", example: "No tests cover currency rounding" },
  { n: "04", name: "Reproducer", verb: "proves", example: "test_refund_requires_owner → FAIL" },
  { n: "05", name: "Fixer", verb: "repairs", example: "routes/refunds.py  +6 −1" },
  { n: "06", name: "Referee", verb: "verifies", example: "before FAIL · after PASS · suite 212/212" },
  { n: "07", name: "Reporter", verb: "explains", example: "Plain-language report in 6 languages" },
];

export const proof = {
  eyebrow: "Proof, not opinions",
  title: ["Every issue comes with", "a test that proves it."],
  body: "No “possible vulnerability” noise. If we can’t reproduce it, we label it unconfirmed — or we drop it. Every fix must turn the failing test green without breaking anything else.",
  cta: "Download a sample report",
};

export const agencies = {
  eyebrow: "For agencies",
  title: ["Your brand on the report.", "Our seal on the trust."],
  points: [
    "Your logo, colours and domain on every report",
    "Resell audits at your price — we bill you wholesale",
    "A badge your clients can show their own customers",
    "Listed in the public directory of verified agencies",
  ],
  cta: "Become a partner",
};

export const compliance = [
  { org: "OWASP", name: "Top 10 · ASVS", note: "Every finding mapped to a control", examples: ["A01 Broken access control", "V4.2.1 Ownership checks", "A02 Cryptographic failures"] },
  { org: "EU", name: "GDPR Art. 32", note: "Evidence of technical measures", examples: ["Access control", "Encryption at rest", "Testing of measures"] },
  { org: "EU", name: "Cyber Resilience Act", note: "Annex I essential requirements", examples: ["No known exploitable flaws", "Secure by default", "Vulnerability handling"] },
  { org: "AICPA", name: "SOC 2", note: "CC6 · CC7 · CC8 evidence", examples: ["CC6.1 Logical access", "CC7.1 Detection", "CC8.1 Change management"] },
  { org: "ISO", name: "27001", note: "Annex A controls (2027)", examples: ["A.8.25 Secure development", "A.8.28 Secure coding", "A.8.29 Security testing"] },
];

export const testimonials = {
  main: {
    quote: "We used to lose two weeks a project arguing about security. Now we send the certificate and the conversation is over.",
    name: "Priya S.",
    role: "Founder, Northwind Studio · Bangalore",
  },
  more: [
    { quote: "The proof tests convinced our client’s CTO in one call.", who: "Marco R. · Tech lead · Lisbon" },
    { quote: "We charge for verification now. It pays for itself.", who: "Ana G. · CEO · Bogotá" },
    { quote: "Finally a report my non-technical clients actually read.", who: "Tomasz K. · Project manager · Kraków" },
  ],
};

export const plans = [
  { id: "free", name: "Free", monthly: 0, features: ["1 public repo audit / month", "Findings only", "Community support"], cta: "Start free" },
  { id: "studio", name: "Studio", monthly: 399, features: ["10 audit credits / month", "Verified fixes as pull requests", "3 seats · white-label reports"], cta: "Choose Studio" },
  { id: "agency", name: "Agency", monthly: 1490, features: ["50 credits · certificates", "Monitoring for 25 projects", "15 seats · SSO"], cta: "Choose Agency", recommended: true },
];

export const faq = [
  { q: "Do you keep our source code?", a: "No. Code is cloned into a single-use sandbox with no internet access and deleted when the audit ends. We keep findings and snippets of at most 20 lines, for as long as you choose." },
  { q: "Which AI models see our code?", a: "Only the code regions our deterministic tools flag, sent through providers under zero-retention agreements. Nothing is used for training. Enterprise plans can use a self-hosted model." },
  { q: "Does a certificate guarantee there are no bugs?", a: "No tool can promise that. A certificate states that a specific commit was audited, that every confirmed issue was fixed and proven by tests, and that a named expert reviewed the result." },
  { q: "Which languages and frameworks do you support?", a: "JavaScript and TypeScript (Node, Next.js, Express, NestJS) and Python (FastAPI, Django, Flask) at launch. More are added each quarter." },
  { q: "Can we run it in our CI pipeline?", a: "Yes. The CLI and GitHub Action run an audit on every pull request and can fail the build on high-severity issues." },
  { q: "Where is our data stored?", a: "In the region you choose at signup — European Union, United States or India — and it never leaves that region." },
];

export const footer = [
  { title: "Product", links: ["How it works", "Pricing", "Verify a certificate", "Changelog"] },
  { title: "Agencies", links: ["Partner programme", "Directory", "Case studies"] },
  { title: "Trust", links: ["Security", "Privacy", "DPA", "Status"] },
  { title: "Company", links: ["About", "State of AI-built code", "Careers", "Contact"] },
];
