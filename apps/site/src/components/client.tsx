"use client";

/* Small interactive islands. Everything else on the page is a Server Component (static HTML). */
import dynamic from "next/dynamic";
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { nav, plans, faq, VERIFY_URL, APP_URL } from "@/content";

const Seal3D = dynamic(() => import("./Seal3D"), { ssr: false, loading: () => <SealStatic /> });

function useReducedMotion() {
  const [reduced, setReduced] = useState(false);
  useEffect(() => {
    const m = matchMedia("(prefers-reduced-motion: reduce)");
    const on = () => setReduced(m.matches);
    on();
    m.addEventListener("change", on);
    return () => m.removeEventListener("change", on);
  }, []);
  return reduced;
}

function hasWebGL() {
  try {
    const c = document.createElement("canvas");
    return !!(c.getContext("webgl2") || c.getContext("webgl"));
  } catch {
    return false;
  }
}

export function SealStatic() {
  return (
    <div className="grid h-full w-full place-items-center" aria-hidden>
      <div className="seal-static"><div className="plate p1" /><div className="plate p2" /><div className="plate p3" /><div className="plate p4" /></div>
    </div>
  );
}

/** Hero seal: WebGL when available, static CSS otherwise (and on first paint). */
export function HeroSeal() {
  const reduced = useReducedMotion();
  const [gl, setGl] = useState<boolean | null>(null);
  useEffect(() => setGl(hasWebGL()), []);
  if (gl === null || !gl) return <SealStatic />;
  return <Seal3D reduced={reduced} />;
}

/** Sticky nav: transparent over the hero, ink with a hairline once scrolled. */
export function Nav() {
  const [scrolled, setScrolled] = useState(false);
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const on = () => setScrolled(window.scrollY > 24);
    on();
    window.addEventListener("scroll", on, { passive: true });
    return () => window.removeEventListener("scroll", on);
  }, []);
  return (
    <header
      className={`fixed inset-x-0 top-0 z-50 transition-colors duration-200 ${scrolled || open ? "border-b border-line bg-ink/92 backdrop-blur-md" : "border-b border-transparent"}`}
    >
      <div className="mx-auto flex h-16 max-w-[1200px] items-center justify-between px-6 lg:px-8">
        <a href="#top" className="flex items-center gap-2.5 text-[16px] font-semibold tracking-tight">
          <Mark /> Attestra
        </a>
        <nav aria-label="Main" className="hidden items-center gap-8 text-[14px] text-muted md:flex">
          {nav.map((n) => (
            <a key={n.label} href={n.href} className="group relative py-1 transition-colors hover:text-paper">
              {n.label}
              <span className="absolute inset-x-0 -bottom-0.5 h-px origin-left scale-x-0 bg-ember transition-transform duration-[120ms] group-hover:scale-x-100" />
            </a>
          ))}
        </nav>
        <div className="hidden items-center gap-2 md:flex">
          <a href={`${APP_URL}/sign-in`} className="rounded-[2px] border border-line-strong px-4 py-2 text-[14px] font-semibold transition hover:border-muted hover:bg-surface-2">Sign in</a>
          <a href="#demo" className="rounded-[2px] bg-ember px-4 py-2 text-[14px] font-semibold text-ink transition hover:-translate-y-px hover:bg-ember-hover">Book a demo</a>
        </div>
        <button className="md:hidden" aria-expanded={open} aria-controls="mobile-nav" onClick={() => setOpen(!open)}>
          <span className="sr-only">Menu</span>
          <span className="block h-px w-5 bg-paper" /><span className="mt-1.5 block h-px w-5 bg-paper" />
        </button>
      </div>
      {open && (
        <nav id="mobile-nav" className="border-t border-line px-6 py-4 md:hidden">
          {nav.map((n) => <a key={n.label} href={n.href} onClick={() => setOpen(false)} className="block py-2.5 text-muted">{n.label}</a>)}
          <a href="#demo" className="mt-3 block rounded-[2px] bg-ember px-4 py-3 text-center font-semibold text-ink">Book a demo</a>
        </nav>
      )}
    </header>
  );
}

export function Mark({ size = 18 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" aria-hidden>
      <rect x="7" y="7" width="18" height="18" transform="rotate(45 16 16)" fill="none" stroke="currentColor" strokeWidth="2.4" />
      <rect x="12.5" y="12.5" width="7" height="7" transform="rotate(45 16 16)" fill="#FF5A1F" />
    </svg>
  );
}

/** Fades content up once when it enters the viewport. Visible by default without JS. */
export function Reveal({ children, delay = 0, className = "" }: { children: ReactNode; delay?: number; className?: string }) {
  const ref = useRef<HTMLDivElement>(null);
  const [state, setState] = useState<"idle" | "armed" | "in">("idle");
  useEffect(() => {
    const el = ref.current;
    if (!el || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    if (el.getBoundingClientRect().top < innerHeight) return; // already on screen: no animation
    setState("armed");
    const io = new IntersectionObserver(([e]) => {
      if (e.isIntersecting) { setState("in"); io.disconnect(); }
    }, { rootMargin: "0px 0px -10% 0px" });
    io.observe(el);
    return () => io.disconnect();
  }, []);
  return (
    <div ref={ref} className={`${state === "armed" ? "reveal-armed" : state === "in" ? "reveal-in" : ""} ${className}`} style={{ transitionDelay: `${delay}ms` }}>
      {children}
    </div>
  );
}

/** Counts up once when visible; renders the final value for no-JS and reduced motion. */
export function CountUp({ value, decimals = 0, suffix = "" }: { value: number; decimals?: number; suffix?: string }) {
  const ref = useRef<HTMLSpanElement>(null);
  const [shown, setShown] = useState(value);
  useEffect(() => {
    const el = ref.current;
    if (!el || matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    let raf = 0;
    const io = new IntersectionObserver(([e]) => {
      if (!e.isIntersecting) return;
      io.disconnect();
      const start = performance.now();
      const tick = (now: number) => {
        const p = Math.min(1, (now - start) / 1100);
        setShown(value * (1 - Math.pow(1 - p, 3)));
        if (p < 1) raf = requestAnimationFrame(tick);
      };
      setShown(0);
      raf = requestAnimationFrame(tick);
    });
    io.observe(el);
    return () => { io.disconnect(); cancelAnimationFrame(raf); };
  }, [value]);
  const fmt = new Intl.NumberFormat("en-US", { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
  return <span ref={ref}>{fmt.format(shown)}{suffix}</span>;
}

export function Pricing() {
  const [yearly, setYearly] = useState(false);
  return (
    <>
      <div className="mt-8 flex justify-center">
        <div role="radiogroup" aria-label="Billing period" className="inline-flex rounded-[2px] border border-line-strong p-1 font-mono text-[12px]">
          {[false, true].map((y) => (
            <button key={String(y)} role="radio" aria-checked={yearly === y} onClick={() => setYearly(y)}
              className={`rounded-[2px] px-4 py-1.5 transition-colors ${yearly === y ? "bg-surface-2 text-paper" : "text-muted hover:text-paper"}`}>
              {y ? "Yearly · −15%" : "Monthly"}
            </button>
          ))}
        </div>
      </div>
      <div className="mt-10 grid gap-4 md:grid-cols-3">
        {plans.map((p) => {
          const price = yearly ? Math.round(p.monthly * 0.85) : p.monthly;
          return (
            <div key={p.id} className={`relative flex flex-col rounded-[6px] border bg-surface p-7 transition-colors duration-[120ms] ${p.recommended ? "border-ember shadow-[0_0_0_1px_var(--color-ember)]" : "border-line hover:border-line-strong"}`}>
              <div className="label text-muted">{p.name}{p.recommended && <span className="ml-2 text-ember">· Recommended</span>}</div>
              <div className="mt-3 flex items-baseline gap-2">
                <span className="display text-[48px]">${price.toLocaleString("en-US")}</span>
                {p.monthly > 0 && <span className="font-mono text-[12px] text-faint">/ month{yearly ? ", billed yearly" : ""}</span>}
              </div>
              <ul className="mt-6 space-y-2.5 text-[14px] text-muted">
                {p.features.map((f) => <li key={f} className="flex gap-2.5"><span className="mt-[9px] h-1.5 w-1.5 flex-none bg-ember" />{f}</li>)}
              </ul>
              <a href={`${APP_URL}/sign-up?plan=${p.id}`} className={`mt-8 block rounded-[2px] px-4 py-2.5 text-center text-[14px] font-semibold transition ${p.recommended ? "bg-ember text-ink hover:-translate-y-px hover:bg-ember-hover" : "border border-line-strong hover:border-muted hover:bg-surface-2"}`}>{p.cta}</a>
            </div>
          );
        })}
      </div>
    </>
  );
}

export function Faq() {
  const [open, setOpen] = useState(0);
  return (
    <div className="divide-y divide-rule border-y border-rule">
      {faq.map((f, i) => {
        const isOpen = open === i;
        return (
          <div key={f.q}>
            <h3>
              <button id={`faq-q${i}`} aria-expanded={isOpen} aria-controls={`faq-a${i}`} onClick={() => setOpen(isOpen ? -1 : i)}
                className="flex w-full items-center justify-between gap-6 py-5 text-left text-[17px] font-medium text-ink transition-colors hover:text-ember-deep">
                {f.q}
                <span aria-hidden className={`font-mono text-[20px] transition-transform duration-200 ${isOpen ? "rotate-45" : ""}`}>+</span>
              </button>
            </h3>
            <div id={`faq-a${i}`} role="region" aria-labelledby={`faq-q${i}`}
              className={`grid transition-[grid-template-rows] duration-200 ease-out ${isOpen ? "grid-rows-[1fr]" : "grid-rows-[0fr]"}`}>
              <p className="overflow-hidden pb-0 text-[15px] leading-relaxed text-body-p">
                <span className="block pb-6 pr-10">{f.a}</span>
              </p>
            </div>
          </div>
        );
      })}
    </div>
  );
}

export function VerifyForm() {
  const [value, setValue] = useState("");
  const [error, setError] = useState<string | null>(null);
  function submit(e: FormEvent) {
    e.preventDefault();
    const slug = value.trim().toLowerCase();
    if (!/^[a-z0-9-]{4,40}$/.test(slug)) {
      setError("Enter a certificate ID like hp-7a1f, or the company’s domain.");
      return;
    }
    location.href = `${VERIFY_URL}/${encodeURIComponent(slug)}`;
  }
  return (
    <form onSubmit={submit} noValidate className="mx-auto mt-10 max-w-[560px]">
      <div className="flex flex-col gap-2 sm:flex-row">
        <label htmlFor="verify" className="sr-only">Certificate ID, company or domain</label>
        <input id="verify" value={value} onChange={(e) => { setValue(e.target.value); setError(null); }}
          placeholder="Certificate ID, company or domain — e.g. hp-7a1f" aria-invalid={!!error} aria-describedby={error ? "verify-err" : undefined}
          className={`h-12 flex-1 rounded-[2px] border bg-white px-4 text-[15px] text-ink placeholder:text-muted-p focus:outline-none focus:ring-2 ${error ? "border-critical-deep focus:ring-critical-deep/25" : "border-ink focus:ring-ember/30"}`} />
        <button className="h-12 rounded-[2px] bg-ink px-6 text-[15px] font-semibold text-paper transition hover:-translate-y-px">Verify</button>
      </div>
      {error && <p id="verify-err" role="alert" className="mt-2 text-left text-[13px] text-critical-deep">{error}</p>}
    </form>
  );
}
