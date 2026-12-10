import type { ReactNode } from "react";
import {
  CountUp, Faq, HeroSeal, Mark, Nav, Pricing, Reveal, VerifyForm,
} from "@/components/client";
import {
  APP_URL, SAMPLE_DATA, agencies, agents, compliance, footer, hero, problem, proof, testimonials, trust,
} from "@/content";

/* Landing page: sections M-01 → M-12 of the UI/UX Design Pack. */

function Container({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <div className={`mx-auto max-w-[1200px] px-6 lg:px-8 ${className}`}>{children}</div>;
}

function Eyebrow({ children, light = false }: { children: ReactNode; light?: boolean }) {
  return <div className={`eyebrow ${light ? "text-ember-deep" : "text-ember"}`}>{children}</div>;
}

function Arrow() {
  return <span aria-hidden className="inline-block transition-transform duration-[120ms] group-hover:translate-x-0.5">→</span>;
}

/* M-01 · Navigation + hero */
function Hero() {
  return (
    <section id="top" className="relative overflow-hidden pt-16">
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(640px_520px_at_74%_46%,rgba(255,90,31,.17),transparent_70%)]" />
      <Container className="relative grid min-h-[calc(100svh-4rem)] items-center gap-6 py-16 lg:grid-cols-[1.02fr_1fr] lg:py-10">
        <div className="relative z-10 max-w-[600px]">
          <Eyebrow>{hero.eyebrow}</Eyebrow>
          <h1 className="display mt-6 text-[52px] sm:text-[68px] lg:text-[76px]">
            {hero.title[0]}<br />{hero.title[1]} <em className="text-ember">{hero.title[2]}</em>
          </h1>
          <p className="mt-7 max-w-[520px] text-[18px] leading-relaxed text-muted">{hero.lead}</p>
          <div className="mt-9 flex flex-col gap-3 sm:flex-row">
            <a href={`${APP_URL}/sign-up`} className="group inline-flex h-12 items-center justify-center gap-2 rounded-[2px] bg-ember px-6 text-[15px] font-semibold text-ink transition hover:-translate-y-px hover:bg-ember-hover hover:shadow-[0_10px_24px_-10px_rgba(255,90,31,.7)]">
              {hero.primary} <Arrow />
            </a>
            <a href="#proof" className="inline-flex h-12 items-center justify-center rounded-[2px] border border-line-strong px-6 text-[15px] font-semibold transition hover:border-muted hover:bg-surface-2">
              {hero.secondary}
            </a>
          </div>
          <p className="mt-8 font-mono text-[12px] leading-6 text-faint">{hero.trust[0]}<br />{hero.trust[1]}</p>
        </div>
        <div className="relative -mx-6 h-[420px] sm:h-[520px] lg:mx-0 lg:h-[640px]">
          <HeroSeal />
        </div>
      </Container>
    </section>
  );
}

/* M-02 · Trust strip */
function TrustStrip() {
  const logoClass: Record<string, string> = {
    sans: "font-sans font-semibold tracking-tight", serif: "font-serif text-[26px]",
    mono: "font-mono font-semibold tracking-[.12em]", "serif-italic": "font-serif italic text-[26px]",
  };
  return (
    <section aria-label="Customers and results" className="border-t border-line">
      <Container className="py-16">
        <p className="label text-center text-faint">{trust.label}</p>
        <ul className="mt-10 grid grid-cols-2 items-center gap-y-8 text-center text-[21px] text-faint sm:grid-cols-3 lg:grid-cols-6">
          {trust.logos.map((l) => (
            <li key={l.name} className={`transition-colors duration-200 hover:text-paper ${logoClass[l.style]}`}>{l.name}</li>
          ))}
        </ul>
        <dl className="mt-16 grid grid-cols-2 border-t border-line lg:grid-cols-4">
          {trust.stats.map((s, i) => (
            <div key={s.label} className={`px-1 pt-8 lg:px-6 ${i > 0 ? "lg:border-l lg:border-line" : ""} ${i % 2 ? "border-l border-line pl-6 lg:pl-6" : ""}`}>
              <dd className="display text-[48px]"><CountUp value={s.value} decimals={s.decimals} suffix={s.suffix} /></dd>
              <dt className="label mt-1 text-faint">{s.label}</dt>
            </div>
          ))}
        </dl>
      </Container>
    </section>
  );
}

/* M-03 · Problem (paper) */
function Problem() {
  return (
    <section className="bg-paper text-ink">
      <Container className="grid gap-14 py-28 lg:grid-cols-[1fr_1fr] lg:py-32">
        <Reveal>
          <Eyebrow light>{problem.eyebrow}</Eyebrow>
          <h2 className="display mt-6 text-[46px] sm:text-[56px]">{problem.title[0]}<br /><em className="text-ember-deep">{problem.title[1]}</em></h2>
          <p className="mt-7 max-w-[500px] text-[18px] leading-relaxed text-body-p">{problem.body}</p>
        </Reveal>
        <div className="grid gap-3 self-center">
          {problem.stats.map((s, i) => (
            <Reveal key={s.value} delay={i * 80}>
              <div className="grid grid-cols-[120px_1fr] items-center gap-4 rounded-[6px] border border-rule bg-card px-6 py-5 transition-colors duration-[120ms] hover:border-muted-p">
                <div className="display text-[36px] text-ember-deep">{s.value}</div>
                <div><div className="font-semibold">{s.title}</div><div className="mt-0.5 font-mono text-[12px] text-muted-p">{s.source}</div></div>
              </div>
            </Reveal>
          ))}
        </div>
      </Container>
    </section>
  );
}

/* M-04 · How it works */
function HowItWorks() {
  return (
    <section id="how" className="scroll-mt-16">
      <Container className="py-28 lg:py-32">
        <div className="grid gap-8 lg:grid-cols-[1.2fr_1fr] lg:items-end">
          <Reveal>
            <Eyebrow>How it works</Eyebrow>
            <h2 className="display mt-6 text-[46px] sm:text-[56px]">Seven specialists.<br /><em className="text-ember">One referee that trusts nothing.</em></h2>
          </Reveal>
          <Reveal delay={80}><p className="text-[17px] leading-relaxed text-muted lg:pb-2">Every candidate issue must be reproduced by a failing test. Every fix must make that test pass without breaking anything else. Then a named human expert reviews the result.</p></Reveal>
        </div>
        <ol className="mt-14 grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-7">
          {agents.map((a, i) => {
            const referee = a.name === "Referee";
            return (
              <Reveal key={a.n} delay={i * 60}>
                <li tabIndex={0} className={`group relative flex h-[210px] flex-col justify-between overflow-hidden rounded-[6px] border bg-surface p-4 transition-colors duration-200 hover:border-line-strong focus:border-line-strong ${referee ? "border-ember shadow-[0_0_40px_-8px_rgba(255,90,31,.35)]" : "border-line"}`}>
                  <span className="font-mono text-[12px] text-ember">{a.n}</span>
                  <div>
                    <div className="display text-[24px]">{a.name}</div>
                    <div className="label mt-1 text-faint">{a.verb}</div>
                    <div className="mt-3 max-h-0 overflow-hidden font-mono text-[11px] leading-snug text-muted opacity-0 transition-all duration-200 group-hover:max-h-16 group-hover:opacity-100 group-focus:max-h-16 group-focus:opacity-100">{a.example}</div>
                  </div>
                </li>
              </Reveal>
            );
          })}
        </ol>
        <Reveal>
          <div className="mt-4 flex flex-col justify-between gap-2 rounded-[6px] border border-line px-6 py-4 text-[15px] sm:flex-row sm:items-center">
            <span>Then a <b>named human expert</b> reviews every finding and signs the certificate.</span>
            <a href="https://docs.attestra.dev/method" className="group font-mono text-[13px] text-ember">Read the method <Arrow /></a>
          </div>
        </Reveal>
      </Container>
    </section>
  );
}

/* M-05 · Proof */
function Proof() {
  return (
    <section id="proof" className="scroll-mt-16 bg-paper text-ink">
      <Container className="grid items-center gap-14 py-28 lg:grid-cols-[.9fr_1.1fr] lg:py-32">
        <Reveal>
          <Eyebrow light>{proof.eyebrow}</Eyebrow>
          <h2 className="display mt-6 text-[46px] sm:text-[54px]">{proof.title[0]} <em className="text-ember-deep">{proof.title[1]}</em></h2>
          <p className="mt-7 max-w-[480px] text-[17px] leading-relaxed text-body-p">{proof.body}</p>
          <a href="#demo" className="group mt-8 inline-flex h-12 items-center gap-2 rounded-[2px] bg-ink px-6 text-[15px] font-semibold text-paper transition hover:-translate-y-px">{proof.cta} <Arrow /></a>
        </Reveal>
        <Reveal delay={100}>
          <figure className="overflow-hidden rounded-[8px] bg-ink text-paper shadow-[0_40px_80px_-30px_rgba(12,14,13,.55)]">
            <div className="flex items-center gap-1.5 border-b border-line bg-[#090a0a] px-4 py-3">
              <i className="h-2.5 w-2.5 rounded-full bg-[#2c3133]" /><i className="h-2.5 w-2.5 rounded-full bg-[#2c3133]" /><i className="h-2.5 w-2.5 rounded-full bg-[#2c3133]" />
              <span className="ml-3 font-mono text-[11px] text-faint">app.attestra.dev / findings / F-0412</span>
            </div>
            <div className="p-6">
              <div className="flex flex-wrap gap-2">
                <span className="rounded-[2px] bg-critical/14 px-2 py-0.5 font-mono text-[11px] font-semibold uppercase text-critical ring-1 ring-inset ring-critical/40">Critical</span>
                <span className="rounded-[2px] bg-verify/12 px-2 py-0.5 font-mono text-[11px] font-semibold uppercase text-verify ring-1 ring-inset ring-verify/35">Fix verified</span>
                <span className="font-mono text-[11px] text-faint">OWASP A01 · ASVS V4.2.1</span>
              </div>
              <figcaption className="display mt-3 text-[26px]">Any logged-in user can refund any order</figcaption>
              <pre className="mt-4 overflow-x-auto rounded-[4px] border border-line bg-[#0a0c0b] py-2 font-mono text-[12.5px] leading-7">
                <code>
                  <span className="block px-4 text-faint">  43      order = await Order.get(order_id)</span>
                  <span className="block bg-critical/12 px-4 text-[#ffb3ba]">− 44      return await stripe_refund(order)</span>
                  <span className="block bg-verify/12 px-4 text-[#9ef0c9]">+ 44      if order is None or order.owner_id != user.id:</span>
                  <span className="block bg-verify/12 px-4 text-[#9ef0c9]">+ 45          raise HTTPException(status_code=404)</span>
                  <span className="block bg-verify/12 px-4 text-[#9ef0c9]">+ 46      return await stripe_refund(order)</span>
                </code>
              </pre>
              <dl className="mt-4 grid grid-cols-[1fr_auto] gap-y-1.5 border-t border-line pt-4 font-mono text-[12.5px]">
                <dt>test_refund_requires_owner · before fix</dt><dd className="font-semibold text-critical">FAIL</dd>
                <dt>test_refund_requires_owner · after fix</dt><dd className="font-semibold text-verify">PASS</dd>
                <dt>existing test suite</dt><dd className="font-semibold text-verify">212 / 212 PASS</dd>
              </dl>
            </div>
          </figure>
        </Reveal>
      </Container>
    </section>
  );
}

/* M-06 · For agencies */
function Agencies() {
  return (
    <section id="agencies" className="scroll-mt-16 overflow-hidden">
      <Container className="grid items-center gap-16 py-28 lg:grid-cols-2 lg:py-32">
        <Reveal>
          <Eyebrow>{agencies.eyebrow}</Eyebrow>
          <h2 className="display mt-6 text-[46px] sm:text-[56px]">{agencies.title[0]}<br /><em className="text-ember">{agencies.title[1]}</em></h2>
          <ul className="mt-8 divide-y divide-line border-y border-line">
            {agencies.points.map((p) => (
              <li key={p} className="flex gap-3 py-3.5 text-[16px] text-muted"><span className="mt-[9px] h-2 w-2 flex-none bg-ember" />{p}</li>
            ))}
          </ul>
          <a href="#demo" className="group mt-9 inline-flex h-12 items-center gap-2 rounded-[2px] bg-ember px-6 text-[15px] font-semibold text-ink transition hover:-translate-y-px hover:bg-ember-hover">{agencies.cta} <Arrow /></a>
        </Reveal>
        <Reveal delay={100}>
          <div className="group relative mx-auto h-[440px] w-full max-w-[460px]" aria-hidden>
            <div className="absolute left-0 top-10 h-[360px] w-[280px] -rotate-[5deg] rounded-[6px] bg-paper p-7 text-ink shadow-2xl transition-transform duration-300 ease-out group-hover:-translate-x-6 group-hover:-rotate-[9deg]">
              <div className="text-[15px] font-bold">northwind<span className="text-ember-deep">.</span></div>
              <div className="display mt-12 text-[28px]">Security report</div>
              <div className="mt-3 h-1.5 w-16 bg-ember-deep" />
              <div className="mt-6 space-y-2"><div className="h-2 w-4/5 rounded bg-paper-2" /><div className="h-2 w-3/5 rounded bg-paper-2" /><div className="h-2 w-2/3 rounded bg-paper-2" /></div>
            </div>
            <div className="absolute right-0 top-0 h-[360px] w-[280px] rotate-[4deg] rounded-[6px] bg-card p-7 text-ink shadow-[0_40px_80px_-20px_rgba(0,0,0,.8)] transition-transform duration-300 ease-out group-hover:translate-x-4 group-hover:rotate-[8deg]">
              <div className="font-serif text-[20px]">Kitebase</div>
              <div className="display mt-10 text-[28px]">Security report</div>
              <div className="mt-3 h-1.5 w-16 bg-[#1f6feb]" />
              <div className="mt-6 space-y-2"><div className="h-2 w-3/4 rounded bg-paper-2" /><div className="h-2 w-5/6 rounded bg-paper-2" /></div>
              <div className="absolute bottom-6 left-7 font-mono text-[11px] font-semibold text-verify-deep">◆ Independently verified by Attestra</div>
            </div>
          </div>
        </Reveal>
      </Container>
    </section>
  );
}

/* M-07 · Verify */
function Verify() {
  return (
    <section id="verify" className="scroll-mt-16 bg-paper text-ink">
      <Container className="py-28 text-center lg:py-32">
        <Reveal>
          <Eyebrow light>Verify</Eyebrow>
          <h2 className="display mt-6 text-[46px] sm:text-[56px]">Someone showed you a badge?<br /><em className="text-ember-deep">Check it in one second.</em></h2>
          <VerifyForm />
          <ul className="mt-8 flex flex-wrap justify-center gap-3 text-[13px]">
            {[["Valid", "bg-verify-deep"], ["Expiring", "bg-[#8a6d1a]"], ["Revoked", "bg-critical-deep"]].map(([t, c]) => (
              <li key={t} className="flex items-center gap-2 rounded-[4px] border border-rule bg-card px-3 py-1.5"><i className={`h-2 w-2 rounded-full ${c}`} />{t}</li>
            ))}
          </ul>
        </Reveal>
      </Container>
    </section>
  );
}

/* M-08 · Compliance */
function Compliance() {
  return (
    <section>
      <Container className="py-28 lg:py-32">
        <Reveal>
          <Eyebrow>Compliance</Eyebrow>
          <h2 className="display mt-6 text-[46px] sm:text-[56px]">One audit. <em className="text-ember">Evidence for every framework.</em></h2>
        </Reveal>
        <div className="mt-14 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          {compliance.map((c, i) => (
            <Reveal key={c.name} delay={i * 60}>
              <div tabIndex={0} className="group h-full rounded-[6px] border border-line bg-surface p-5 transition-colors duration-200 hover:border-line-strong focus:border-line-strong">
                <div className="font-mono text-[12px] text-ember">{c.org}</div>
                <div className="display mt-3 text-[24px]">{c.name}</div>
                <div className="mt-2 text-[13px] text-muted">{c.note}</div>
                <ul className="mt-4 space-y-1 border-t border-line pt-3 font-mono text-[11px] text-faint transition-colors group-hover:text-muted">
                  {c.examples.map((e) => <li key={e}>{e}</li>)}
                </ul>
              </div>
            </Reveal>
          ))}
        </div>
        <p className="mt-6 text-[13px] text-faint">Attestra provides evidence, not legal certification. Your auditor decides compliance.</p>
      </Container>
    </section>
  );
}

/* M-09 · Testimonials */
function Testimonials() {
  return (
    <section className="bg-paper text-ink">
      <Container className="grid gap-14 py-28 lg:grid-cols-[1.35fr_1fr] lg:py-32">
        <Reveal>
          <figure>
            <blockquote className="display text-[34px] leading-[1.18] sm:text-[42px]">
              “{testimonials.main.quote.replace(/ over\.$/, "")} <em className="text-ember-deep">over.</em>”
            </blockquote>
            <figcaption className="mt-8 flex items-center gap-3">
              <span className="grid h-10 w-10 place-items-center rounded-full bg-ink font-mono text-[12px] font-semibold text-paper">PS</span>
              <span><b>{testimonials.main.name}</b><br /><span className="text-[14px] text-muted-p">{testimonials.main.role}</span></span>
            </figcaption>
          </figure>
        </Reveal>
        <div className="grid content-center gap-3">
          {testimonials.more.map((t, i) => (
            <Reveal key={t.who} delay={i * 80}>
              <figure className="rounded-[6px] border border-rule bg-card p-5">
                <blockquote className="text-[16px]">“{t.quote}”</blockquote>
                <figcaption className="label mt-2 text-muted-p">{t.who}</figcaption>
              </figure>
            </Reveal>
          ))}
        </div>
      </Container>
    </section>
  );
}

/* M-10 · Pricing */
function PricingSection() {
  return (
    <section id="pricing" className="scroll-mt-16">
      <Container className="py-28 lg:py-32">
        <Reveal className="text-center">
          <Eyebrow>Pricing</Eyebrow>
          <h2 className="display mt-6 text-[46px] sm:text-[56px]">Start free. <em className="text-ember">Pay per verified project.</em></h2>
        </Reveal>
        <Pricing />
        <p className="mt-6 text-center font-mono text-[12px] text-faint">Prices in USD · local pricing for India and Latin America · Enterprise from $60k / year</p>
      </Container>
    </section>
  );
}

/* M-11 · FAQ */
function FaqSection() {
  return (
    <section className="bg-paper text-ink">
      <Container className="grid gap-12 py-28 lg:grid-cols-[.8fr_1.2fr] lg:py-32">
        <Reveal>
          <Eyebrow light>Questions</Eyebrow>
          <h2 className="display mt-6 text-[46px] sm:text-[52px]">What people ask <em className="text-ember-deep">before trusting us.</em></h2>
        </Reveal>
        <Faq />
      </Container>
    </section>
  );
}

/* M-12 · Final CTA + footer */
function FinalCta() {
  return (
    <section id="demo" className="relative scroll-mt-16 overflow-hidden border-b border-line">
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(600px_300px_at_50%_100%,rgba(255,90,31,.22),transparent_70%)]" />
      <Container className="relative py-32 text-center">
        <h2 className="display text-[48px] sm:text-[68px]">Audit your first repo <em className="text-ember">in 15 minutes.</em></h2>
        <div className="mt-10 flex flex-col justify-center gap-3 sm:flex-row">
          <a href={`${APP_URL}/sign-up`} className="group inline-flex h-12 items-center justify-center gap-2 rounded-[2px] bg-ember px-6 text-[15px] font-semibold text-ink transition hover:-translate-y-px hover:bg-ember-hover">Audit a repo free <Arrow /></a>
          <a href="mailto:hello@attestra.dev" className="inline-flex h-12 items-center justify-center rounded-[2px] border border-line-strong px-6 text-[15px] font-semibold transition hover:border-muted hover:bg-surface-2">Talk to us</a>
        </div>
      </Container>
    </section>
  );
}

function Footer() {
  return (
    <footer>
      <Container className="grid gap-10 py-16 text-[14px] sm:grid-cols-2 lg:grid-cols-[1.5fr_repeat(4,1fr)]">
        <div>
          <div className="flex items-center gap-2.5 text-[16px] font-semibold"><Mark /> Attestra</div>
          <p className="mt-3 max-w-[260px] text-muted">Independent verification for AI-built software.</p>
          <div className="mt-6 inline-flex items-center gap-2 rounded-[2px] border border-line-strong px-3 py-1.5 font-mono text-[12px] text-muted">English · USD ▾</div>
        </div>
        {footer.map((col) => (
          <nav key={col.title} aria-label={col.title}>
            <h3 className="label text-paper">{col.title}</h3>
            <ul className="mt-4 space-y-2.5 text-muted">
              {col.links.map((l) => <li key={l}><a href="#" className="hover:text-paper hover:underline hover:underline-offset-4">{l}</a></li>)}
            </ul>
          </nav>
        ))}
      </Container>
      <Container className="flex flex-col justify-between gap-2 border-t border-line py-6 font-mono text-[12px] text-faint sm:flex-row">
        <span>© 2027 Attestra · Data regions: EU · US · India</span>
        <span>SOC 2 Type II in progress · ISO 27001 planned</span>
      </Container>
    </footer>
  );
}

function SampleNotice() {
  if (!SAMPLE_DATA) return null;
  return (
    <div role="note" className="fixed bottom-4 left-4 z-50 rounded-[2px] border border-medium/50 bg-ink/95 px-3 py-1.5 font-mono text-[11px] text-medium">
      Preview · figures, logos and quotes are sample data
    </div>
  );
}

export default function Home() {
  return (
    <>
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[60] focus:rounded-[2px] focus:bg-ember focus:px-4 focus:py-2 focus:text-ink">Skip to content</a>
      <Nav />
      <main id="main">
        <Hero />
        <TrustStrip />
        <Problem />
        <HowItWorks />
        <Proof />
        <Agencies />
        <Verify />
        <Compliance />
        <Testimonials />
        <PricingSection />
        <FaqSection />
        <FinalCta />
      </main>
      <Footer />
      <SampleNotice />
    </>
  );
}
