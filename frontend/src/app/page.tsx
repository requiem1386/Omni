import Image from "next/image";
import Link from "next/link";
import {
  ArrowRight,
  Bot,
  BrainCircuit,
  Code2,
  Camera,
  PenTool,
  Share2,
  ChartNoAxesCombined,
  FolderKanban,
  Workflow,
  Globe,
  MessageCircle,
  Mail,
  Command,
  Sparkles,
  ShieldCheck,
  Layers3,
  ChevronRight,
  Zap,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";

import { OmniLogo } from "@/components/brand/omni-logo";
import { agents } from "@/lib/agents";
import { InteractiveCore, InteractiveTilt, LandingMotionProvider } from "@/components/landing/landing-motion";

const agentIcons: Record<string, LucideIcon> = {
  general: BrainCircuit,
  research: Globe,
  coding: Code2,
  content: PenTool,
  social_media: Share2,

  file_management: FolderKanban,
  automation: Workflow,
  browser: Bot,
  communication: MessageCircle,
};

const capabilities = [
  {
    icon: BrainCircuit,
    number: "01",
    title: "Shared intelligence",
    description:
      "A shared memory layer helps the workspace build on useful context and keep work connected.",
  },
  {
    icon: Workflow,
    number: "02",
    title: "Coordinated execution",
    description:
      "Break complex goals into manageable steps and coordinate specialized agents around the task.",
  },
  {
    icon: ShieldCheck,
    number: "03",
    title: "Human-directed control",
    description:
      "Keep important actions under your control with permissions and approval-based execution.",
  },
];

const workflowSteps = [
  {
    number: "01",
    title: "Describe your goal",
    text: "Tell OmniAI what you want to accomplish in natural language.",
  },
  {
    number: "02",
    title: "Plan and coordinate",
    text: "Organize the work into steps and identify the right specialists.",
  },
  {
    number: "03",
    title: "Work toward results",
    text: "Bring research, code, analysis, content, and workflows together.",
  },
];

export default function HomePage() {
  return (
    <LandingMotionProvider><main className="landing-page relative min-h-screen overflow-hidden bg-[#090B14] text-[#F4F5FA]">
      <div className="landing-grid pointer-events-none absolute inset-0" aria-hidden="true" />
      <div className="landing-glow landing-glow-one pointer-events-none absolute" aria-hidden="true" />
      <div className="landing-glow landing-glow-two pointer-events-none absolute" aria-hidden="true" />

      <header className="landing-header sticky top-0 z-50 border-b border-white/[0.06]">
        <div className="mx-auto flex h-[76px] max-w-[1440px] items-center justify-between px-5 sm:px-8 lg:px-12">
          <Link
            href="/"
            className="omni-brand-lockup text-[23px] font-bold tracking-tight"
            aria-label="OmniAI home"
          >
            <OmniLogo size={42} />
            <span>
              Omni<span className="text-[#A78BFA]">AI</span>
            </span>
          </Link>

          <nav className="hidden items-center gap-9 text-[13px] font-medium text-[#A5A9BC] lg:flex">
            <a href="#agents" className="landing-nav-link">AI Agents</a>
            <a href="#capabilities" className="landing-nav-link">Capabilities</a>
            <a href="#how-it-works" className="landing-nav-link">How it works</a>
            <a href="#about" className="landing-nav-link">About us</a>
          </nav>

          <div className="flex items-center gap-3">
            <Link
              href="/login"
              className="hidden rounded-xl px-4 py-2.5 text-[13px] font-semibold text-[#C5C7D5] transition hover:text-white sm:inline-flex"
            >
              Sign in
            </Link>
            <Link
              href="/signup"
              className="landing-button-primary inline-flex items-center gap-2 rounded-xl px-4 py-2.5 text-[13px] font-semibold text-white sm:px-5"
            >
              Get started <ArrowRight size={15} />
            </Link>
          </div>
        </div>
      </header>

      <section className="relative mx-auto grid min-h-[690px] max-w-[1440px] items-center gap-14 px-5 pb-24 pt-20 sm:px-8 lg:grid-cols-[1.08fr_.92fr] lg:px-12 lg:pb-32 lg:pt-24">
        <div className="relative z-10">
          <div className="landing-eyebrow mb-8 inline-flex items-center gap-2 rounded-full px-4 py-2.5 text-[10px] font-bold tracking-[2px] text-[#C3B2FF] sm:text-[11px]">
            <span className="landing-eyebrow-dot" />
            THE INTELLIGENT AI WORKFORCE
          </div>

          <h1 className="max-w-[760px] text-[clamp(45px,6.4vw,82px)] font-bold leading-[1.06] tracking-[-4px]">
            One vision.
            <span className="landing-gradient-text block">Nine specialists.</span>
            <span className="block text-white">Infinite potential.</span>
          </h1>

          <p className="mt-8 max-w-[590px] text-[15px] leading-[2] text-[#9DA3B8] sm:text-[17px]">
            Meet a new kind of AI workspace. Bring research, software
            development, content creation, and automation
            together with a coordinated team of specialized AI agents.
          </p>

          <div className="mt-10 flex flex-wrap gap-4">
            <Link
              href="/signup"
              className="landing-button-primary inline-flex items-center gap-3 rounded-xl px-7 py-4 text-sm font-bold text-white"
            >
              Build with OmniAI <ArrowRight size={17} />
            </Link>
            <a
              href="#agents"
              className="landing-button-secondary inline-flex items-center gap-3 rounded-xl px-7 py-4 text-sm font-semibold text-[#D9D9E8]"
            >
              Meet the agents <ChevronRight size={16} />
            </a>
          </div>

          <div className="mt-12 flex flex-wrap items-center gap-x-7 gap-y-3 text-[11px] font-medium text-[#858BA2]">
            <span className="inline-flex items-center gap-2">
              <Layers3 size={15} className="text-[#A78BFA]" /> One connected workspace
            </span>
            <span className="inline-flex items-center gap-2">
              <ShieldCheck size={15} className="text-[#36D9E8]" /> Human-directed control
            </span>
          </div>
        </div>

        <div className="relative mx-auto flex w-full max-w-[570px] items-center justify-center py-8 lg:py-0">
          <div className="landing-orbit landing-orbit-outer" />
          <div className="landing-orbit landing-orbit-inner" />
          <div className="landing-hero-halo" />

          <InteractiveCore className="landing-core-card relative z-10 flex aspect-square w-[min(76vw,410px)] flex-col items-center justify-center rounded-[34px]">
            <div className="landing-core-ring flex h-36 w-36 items-center justify-center rounded-[34px]">
              <OmniLogo size={112} animated />
            </div>
            <div className="mt-7 text-center">
              <div className="text-[25px] font-bold tracking-[-1px]">
                Omni<span className="text-[#A78BFA]">AI</span>
              </div>
              <p className="mt-2 text-[10px] font-semibold tracking-[3px] text-[#8C92AA]">
                INTELLIGENCE WITHOUT LIMITS
              </p>
            </div>

            <div className="landing-core-line mt-7 h-px w-2/3" />
            <div className="mt-5 flex items-center gap-2 text-[10px] font-medium text-[#9EA5BC]">
              <Sparkles size={13} className="text-[#A78BFA]" />
              A connected AI workforce
            </div>
          </InteractiveCore>

          <div className="landing-float-card landing-float-top absolute left-0 top-[12%] z-20 flex items-center gap-3 rounded-2xl p-3.5 sm:p-4">
            <div className="landing-float-icon violet"><BrainCircuit size={19} /></div>
            <div>
              <div className="text-xs font-semibold text-white">Intelligent planning</div>
              <div className="mt-1 text-[10px] text-[#8F96AC]">Understand · Plan · Coordinate</div>
            </div>
          </div>

          <div className="landing-float-card landing-float-bottom absolute bottom-[11%] right-0 z-20 flex items-center gap-3 rounded-2xl p-3.5 sm:p-4">
            <div className="landing-float-icon cyan"><Workflow size={19} /></div>
            <div>
              <div className="text-xs font-semibold text-white">Connected workflows</div>
              <div className="mt-1 text-[10px] text-[#8F96AC]">One goal, coordinated work</div>
            </div>
          </div>
        </div>
      </section>

      <section className="relative border-y border-white/[0.06] bg-white/[0.018]">
        <div className="mx-auto grid max-w-[1440px] grid-cols-2 gap-8 px-5 py-8 sm:px-8 md:grid-cols-4 lg:px-12">
          {[
            ["10", "Specialized agents"],
            ["01", "Connected workspace"],
            ["∞", "Ideas to explore"],
            ["YOU", "In control"],
          ].map(([value, label]) => (
            <div key={label} className="text-center">
              <div className="text-[27px] font-bold tracking-tight text-white sm:text-[32px]">
                {value}
              </div>
              <div className="mt-1 text-[10px] font-semibold tracking-[1.5px] text-[#858BA2] sm:text-[11px]">
                {label.toUpperCase()}
              </div>
            </div>
          ))}
        </div>
      </section>

      <section data-reveal id="agents" className="landing-section relative mx-auto max-w-[1440px] px-5 py-28 sm:px-8 lg:px-12">
        <div className="mx-auto mb-16 max-w-[720px] text-center">
          <div className="landing-section-label">MEET YOUR TEAM</div>
          <h2 className="mt-5 text-4xl font-bold tracking-[-1.8px] sm:text-5xl">
            Nine specialists.
            <span className="landing-gradient-text block">One powerful team.</span>
          </h2>
          <p className="mx-auto mt-6 max-w-[620px] text-sm leading-8 text-[#9299AF] sm:text-base">
            Each agent has a distinct area of responsibility. Together, they
            form the foundation of an intelligent workforce designed to help
            you move from ideas to organized execution.
          </p>
        </div>

        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5">
          {agents.map((agent) => {
            const Icon = agentIcons[agent.id] ?? Bot;

            return (
              <article
                key={agent.id}
                className="landing-agent-card group relative flex min-h-[245px] flex-col rounded-2xl p-5"
              >
                <div className="flex items-center justify-between">
                  <div className="landing-agent-icon flex h-11 w-11 items-center justify-center rounded-xl">
                    <Icon size={20} strokeWidth={1.7} />
                  </div>
                  <span className="text-[10px] font-bold tracking-[1.5px] text-[#656D86]">
                    {agent.number}
                  </span>
                </div>

                <h3 className="mt-6 text-[16px] font-bold text-[#F2F1FA]">
                  {agent.name}
                </h3>
                <p className="mt-2 text-[11px] leading-[1.8] text-[#9299AF]">
                  {agent.description}
                </p>

                <div className="mt-auto flex flex-wrap gap-1.5 pt-5">
                  {agent.skills.slice(0, 3).map((skill) => (
                    <span
                      key={skill}
                      className="rounded-md border border-white/[0.07] bg-white/[0.025] px-2 py-1 text-[9px] font-medium text-[#A9ADC0]"
                    >
                      {skill}
                    </span>
                  ))}
                </div>
                <div className="landing-card-accent absolute bottom-0 left-5 right-5 h-px opacity-0 transition-opacity duration-300 group-hover:opacity-100" />
              </article>
            );
          })}
        </div>
      </section>

      <section data-reveal id="capabilities" className="relative border-y border-white/[0.06] bg-[#0D1020]">
        <div className="mx-auto max-w-[1440px] px-5 py-28 sm:px-8 lg:px-12">
          <div className="grid gap-14 lg:grid-cols-[.85fr_1.15fr] lg:items-center">
            <div>
              <div className="landing-section-label">BUILT FOR MORE THAN CHAT</div>
              <h2 className="mt-5 text-4xl font-bold leading-tight tracking-[-1.8px] sm:text-5xl">
                An intelligent
                <span className="landing-gradient-text block">way to work.</span>
              </h2>
              <p className="mt-6 max-w-[490px] text-sm leading-8 text-[#9299AF]">
                OmniAI is designed around coordinated work, shared context,
                and people staying in control. Not just isolated conversations.
              </p>
            </div>

            <div className="grid gap-4">
              {capabilities.map(({ icon: Icon, number, title, description }) => (
                <article key={number} className="landing-capability-card flex gap-5 rounded-2xl p-6 sm:p-7">
                  <div className="landing-capability-icon flex h-12 w-12 shrink-0 items-center justify-center rounded-xl">
                    <Icon size={21} />
                  </div>
                  <div>
                    <div className="text-[10px] font-bold tracking-[1.5px] text-[#8B80BC]">
                      CAPABILITY {number}
                    </div>
                    <h3 className="mt-2 text-lg font-bold text-white">{title}</h3>
                    <p className="mt-2 text-xs leading-7 text-[#9299AF] sm:text-sm">
                      {description}
                    </p>
                  </div>
                </article>
              ))}
            </div>
          </div>
        </div>
      </section>

      <section data-reveal id="how-it-works" className="landing-section mx-auto max-w-[1440px] px-5 py-28 sm:px-8 lg:px-12">
        <div className="text-center">
          <div className="landing-section-label">FROM IDEA TO EXECUTION</div>
          <h2 className="mt-5 text-4xl font-bold tracking-[-1.8px] sm:text-5xl">
            A clearer way to
            <span className="landing-gradient-text"> get things done.</span>
          </h2>
        </div>

        <div className="relative mt-16 grid gap-5 md:grid-cols-3">
          {workflowSteps.map((step, index) => (
            <article key={step.number} className="landing-step-card relative rounded-2xl p-7">
              <div className="flex items-center justify-between">
                <span className="text-[12px] font-bold tracking-[2px] text-[#A78BFA]">
                  STEP {step.number}
                </span>
                <div className="landing-step-icon flex h-10 w-10 items-center justify-center rounded-xl">
                  {index === 0 ? <MessageCircle size={18} /> : index === 1 ? <BrainCircuit size={18} /> : <Zap size={18} />}
                </div>
              </div>
              <h3 className="mt-9 text-xl font-bold text-white">{step.title}</h3>
              <p className="mt-3 text-sm leading-7 text-[#9299AF]">{step.text}</p>
              {index < 2 && (
                <div className="absolute -right-3 top-1/2 z-10 hidden h-7 w-7 -translate-y-1/2 items-center justify-center rounded-full border border-[#34304F] bg-[#151426] text-[#A78BFA] md:flex">
                  <ArrowRight size={13} />
                </div>
              )}
            </article>
          ))}
        </div>
      </section>

      <section data-reveal id="about" className="relative overflow-hidden border-y border-white/[0.06] bg-[#0D1020]">
        <div className="mx-auto grid max-w-[1440px] gap-12 px-5 py-24 sm:px-8 lg:grid-cols-[.75fr_1.25fr] lg:items-center lg:px-12">
          <div className="flex justify-center">
            <div className="landing-founder-frame flex h-[260px] w-[260px] items-center justify-center overflow-hidden rounded-[34px]">
  <Image
    src="/parsa-founder.webp"
    alt="Parsa Mirmohammadzade"
    width={520}
    height={520}
    priority
    className="h-full w-full rounded-[28px] object-cover object-center"
  />
</div>
          </div>

          <div className="max-w-[680px]">
            <div className="landing-section-label">THE PERSON BEHIND OMNIAI</div>
            <h2 className="mt-5 text-4xl font-bold tracking-[-1.8px] sm:text-5xl">
              Built with curiosity.
              <span className="landing-gradient-text block">Driven by possibility.</span>
            </h2>
            <h3 className="mt-8 text-xl font-bold text-white">
              Parsa Mirmohammadzade
            </h3>
            <div className="mt-2 text-xs font-semibold tracking-[1px] text-[#A78BFA]">
              FOUNDER &amp; AI ENGINEER
            </div>
            <p className="mt-5 max-w-[590px] text-sm leading-8 text-[#9AA1B5]">
              A Computer Engineering student passionate about Artificial
              Intelligence, Machine Learning, and building intelligent
              software systems.
            </p>

            <div className="mt-7 flex flex-wrap gap-3">
              <a
                href="https://github.com/requiem1386"
                target="_blank"
                rel="noreferrer"
                aria-label="GitHub"
                className="landing-social-link"
              >
                <svg viewBox="0 0 24 24" width="18" height="18" fill="currentColor" aria-hidden="true"><path d="M12 .9a11.1 11.1 0 0 0-3.51 21.63c.55.1.76-.24.76-.53v-2.08c-3.1.67-3.76-1.32-3.76-1.32-.5-1.29-1.24-1.63-1.24-1.63-1.01-.69.08-.68.08-.68 1.12.08 1.71 1.15 1.71 1.15 1 1.7 2.63 1.21 3.27.93.1-.72.39-1.21.71-1.49-2.47-.28-5.07-1.24-5.07-5.5 0-1.22.44-2.21 1.15-2.99-.12-.28-.5-1.42.11-2.95 0 0 .94-.3 3.05 1.14a10.6 10.6 0 0 1 5.55 0c2.11-1.44 3.05-1.14 3.05-1.14.61 1.53.23 2.67.11 2.95.72.78 1.15 1.77 1.15 2.99 0 4.27-2.6 5.21-5.08 5.49.4.35.76 1.02.76 2.06V22c0 .29.2.63.77.52A11.1 11.1 0 0 0 12 .9Z"/></svg> GitHub
              </a>
              <a
                href="https://www.instagram.com/parsamohmadzade/"
                target="_blank"
                rel="noreferrer"
                aria-label="Instagram"
                className="landing-social-link"
              >
                <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true"><rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="12" cy="12" r="4"/><circle cx="18" cy="6" r="1" fill="currentColor" stroke="none"/></svg> Instagram
              </a>
              <a href="mailto:mirparsa896@gmail.com" className="landing-social-link">
                <svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d="M3 18V6l9 7 9-7v12"/><path d="M3 6l9 7 9-7"/></svg> Gmail
              </a>
            </div>
          </div>
        </div>
      </section>

      <section className="mx-auto max-w-[1440px] px-5 py-24 sm:px-8 lg:px-12">
        <div className="landing-cta relative overflow-hidden rounded-[28px] px-7 py-16 text-center sm:px-12 sm:py-20">
          <div className="landing-cta-glow" />
          <div className="relative z-10">
            <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl border border-[#A78BFA]/25 bg-[#8057F5]/15">
              <Command size={25} className="text-[#C3B2FF]" />
            </div>
            <h2 className="mx-auto mt-7 max-w-[720px] text-4xl font-bold tracking-[-1.8px] sm:text-5xl">
              Your next big idea
              <span className="landing-gradient-text block">starts here.</span>
            </h2>
            <p className="mx-auto mt-5 max-w-[530px] text-sm leading-8 text-[#A4A8BA]">
              Bring your goals, explore what a coordinated AI workforce can
              help you build, and take the next step with OmniAI.
            </p>
            <Link
              href="/signup"
              className="landing-button-primary mt-9 inline-flex items-center gap-3 rounded-xl px-8 py-4 text-sm font-bold text-white"
            >
              Get started with OmniAI <ArrowRight size={17} />
            </Link>
          </div>
        </div>
      </section>

      <footer className="border-t border-white/[0.07]">
        <div className="mx-auto flex max-w-[1440px] flex-col gap-7 px-5 py-9 sm:px-8 md:flex-row md:items-center md:justify-between lg:px-12">
          <Link href="/" className="omni-brand-lockup text-xl font-bold tracking-tight">
            <OmniLogo size={34} />
            <span>Omni<span className="text-[#A78BFA]">AI</span></span>
          </Link>

          <div className="flex flex-wrap items-center gap-x-7 gap-y-3 text-xs text-[#9299AF]">
            <a href="#agents" className="landing-footer-link">AI Agents</a>
            <a href="#capabilities" className="landing-footer-link">Capabilities</a>
            <Link href="/about" className="landing-footer-link">About</Link>
            <Link href="/login" className="landing-footer-link">Sign in</Link>
            <Link href="/signup" className="landing-footer-link">Create account</Link>
          </div>

          <p className="text-[11px] text-[#737991]">
            © 2026 OmniAI. Intelligence Without Limits.
          </p>
        </div>
      </footer>
    </main></LandingMotionProvider>
  );
}








