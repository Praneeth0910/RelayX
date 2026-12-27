import type { Metadata } from "next";
import Link from "next/link";
import {
  Activity,
  ArrowRight,
  ArrowUpRight,
  Check,
  ClipboardList,
  Clock3,
  Languages,
  MessageCircle,
  PackageCheck,
  ScanLine,
  ShieldCheck,
  Truck,
  Waypoints,
} from "lucide-react";
import styles from "./page.module.css";

export const metadata: Metadata = {
  title: { absolute: "Delivery recovery overview · RelayX" },
  description:
    "RelayX turns delivery exceptions into clear, consent-led recovery workflows with evidence-backed outcomes.",
  openGraph: {
    title: "RelayX — Delivery recovery overview",
    description:
      "A multilingual, reliability-first delivery recovery workspace.",
  },
  twitter: {
    title: "RelayX — Delivery recovery overview",
    description:
      "A multilingual, reliability-first delivery recovery workspace.",
  },
};

export default function HomePage() {
  const localJudgeDemo = process.env.NEXT_PUBLIC_RELAYX_DEMO_MODE === "true";

  return (
    <main className={styles.page} id="main-content">
      <a className={styles.skipLink} href="#explore">
        Skip to preview destinations
      </a>

      <header className={styles.header}>
        <div className={styles.container}>
          <Link className={styles.brand} href="/" aria-label="RelayX home">
            <span className={styles.brandMark}>
              <Activity size={18} strokeWidth={2.4} aria-hidden="true" />
            </span>
            <span className={styles.brandName}>
              relay<span>x</span>
            </span>
          </Link>

          <nav className={styles.headerNav} aria-label="Main navigation">
            <a href="#how-it-works">How it works</a>
            <a href="#evidence">Evidence</a>
            <a href="#trust">Trust model</a>
          </nav>

          <div className={styles.headerActions}>
            <span className={styles.previewBadge}>
              <span aria-hidden="true" />
              {localJudgeDemo ? "Local judge demo" : "Synthetic preview"}
            </span>
            <Link className={styles.headerCta} href="/dashboard">
              Open workspace <ArrowUpRight size={15} aria-hidden="true" />
            </Link>
          </div>
        </div>
      </header>

      <div className={styles.container}>
        <section className={styles.hero} aria-labelledby="hero-title">
          <div className={styles.heroCopy}>
            <p className={styles.eyebrow}>
              <span className={styles.eyebrowMark} />
              LAST-MILE EXCEPTION CONTROL ROOM
            </p>
            <h1 id="hero-title">
              A clearer path through delivery{" "}
              <em>exceptions.</em>
            </h1>
            <p className={styles.heroLead}>
              A failed delivery should not become a lost customer. RelayX brings
              the customer conversation, operator decisions, and delivery
              evidence into one accountable recovery journey.
            </p>

            <div className={styles.heroActions}>
              <Link className={styles.primaryAction} href="/dashboard">
                Open operations overview{" "}
                <ArrowRight size={17} aria-hidden="true" />
              </Link>
              <Link className={styles.secondaryAction} href="/chat">
                Explore customer chat <ArrowUpRight size={16} aria-hidden="true" />
              </Link>
            </div>

            <div className={styles.heroAssurance}>
              <ShieldCheck size={17} aria-hidden="true" />
              <p>
                Understand the customer. Validate the policy. Verify the
                outcome.
              </p>
            </div>

            <p className={styles.heroFootnote}>
              {localJudgeDemo
                ? "Local judge demo · synthetic PostgreSQL records · external AI and TMS writes disabled."
                : "Synthetic preview · no real customers, shipment records, carrier requests, or external AI calls."}
            </p>
          </div>

          <div
            className={styles.heroVisual}
            aria-label="Illustrative synthetic delivery exception case preview"
          >
            <div className={styles.visualGlow} />
            <div className={styles.visualTopline}>
              <span className={styles.visualWordmark}>
                <span className={styles.visualWordmarkIcon}>
                  <ScanLine size={13} aria-hidden="true" />
                </span>
                RELAYX / CASE VIEW
              </span>
              <span className={styles.visualPreview}>SYNTHETIC PREVIEW</span>
            </div>

            <div className={styles.caseCard}>
              <div className={styles.caseCardTop}>
                <div>
                  <p className={styles.cardEyebrow}>NDR EXCEPTION DOSSIER</p>
                  <h2>Customer unavailable</h2>
                  <p className={styles.caseReference}>DEMO-1042 <span>·</span> COD shipment</p>
                </div>
                <span className={styles.caseIcon}>
                  <PackageCheck size={23} aria-hidden="true" />
                </span>
              </div>

              <div className={styles.caseDivider} />

              <div className={styles.caseMeta}>
                <div>
                  <span>RECOVERY STATE</span>
                  <strong className={styles.statePending}>
                    <i /> Awaiting confirmation
                  </strong>
                </div>
                <div>
                  <span>SHIPMENT OUTCOME</span>
                  <strong className={styles.stateUnknown}>Not yet known</strong>
                </div>
              </div>

              <div className={styles.routeBlock}>
                <div className={styles.routeHeading}>
                  <span>THE RECOVERY ROUTE</span>
                  <span>01 — 04</span>
                </div>
                <ol className={styles.routeList}>
                  <li className={styles.routeComplete}>
                    <span className={styles.routeNode}>
                      <Check size={11} aria-hidden="true" />
                    </span>
                    <span className={styles.routeText}>
                      <strong>Exception received</strong>
                      <small>Delivery attempt recorded</small>
                    </span>
                    <span className={styles.routeStatus}>RECORDED</span>
                  </li>
                  <li className={styles.routeComplete}>
                    <span className={styles.routeNode}>
                      <Check size={11} aria-hidden="true" />
                    </span>
                    <span className={styles.routeText}>
                      <strong>Customer context</strong>
                      <small>Reason and preference captured</small>
                    </span>
                    <span className={styles.routeStatus}>CAPTURED</span>
                  </li>
                  <li className={styles.routeCurrent}>
                    <span className={styles.routeNode}>
                      <span />
                    </span>
                    <span className={styles.routeText}>
                      <strong>Explicit confirmation</strong>
                      <small>Customer approval still required</small>
                    </span>
                    <span className={styles.routeStatus}>PENDING</span>
                  </li>
                  <li className={styles.routeFuture}>
                    <span className={styles.routeNode} />
                    <span className={styles.routeText}>
                      <strong>Shipment verification</strong>
                      <small>Only trusted carrier evidence can confirm</small>
                    </span>
                    <span className={styles.routeStatus}>UNKNOWN</span>
                  </li>
                </ol>
              </div>

              <div className={styles.caseCardFoot}>
                <span className={styles.footSignal}>
                  <ShieldCheck size={14} aria-hidden="true" />
                  Policy before action
                </span>
                <span className={styles.footNotSent}>NO CARRIER WRITE SENT</span>
              </div>
            </div>

            <div className={styles.floatingStamp}>
              <span className={styles.stampIcon}>
                <Waypoints size={17} aria-hidden="true" />
              </span>
              <span>
                <strong>One accountable route</strong>
                <small>Signal → consent → evidence</small>
              </span>
            </div>

            <div className={styles.visualIndex}>
              <span>FIG. 01</span>
              <span>ILLUSTRATIVE CASE · NOT LIVE DATA</span>
            </div>
          </div>
        </section>

        <section className={styles.previewBoundary} aria-label="Preview limitations">
          <span className={styles.previewBoundaryIcon}><ShieldCheck size={18} aria-hidden="true" /></span>
          <div>
            <strong>{localJudgeDemo ? "Local judge demo · synthetic PostgreSQL records" : "Synthetic preview · no live operations"}</strong>
            <p>
              {localJudgeDemo
                ? "This local demo uses synthetic records. It does not contact real customers, access real shipment records, or write to the TMS."
                : "This preview does not contact customers, access real shipment records, change a delivery, call the TMS, or invoke an external AI provider."}
            </p>
          </div>
          <span className={styles.previewBoundaryTag}>NO LIVE CARRIER ACTIONS</span>
        </section>

        <section className={styles.principles} aria-label="RelayX principles">
          <p>BUILT FOR THE MOMENT AFTER A FAILED DELIVERY</p>
          <div className={styles.principleList}>
            <span><Languages size={15} aria-hidden="true" /> Multilingual by design</span>
            <i />
            <span><ShieldCheck size={15} aria-hidden="true" /> Policy before action</span>
            <i />
            <span><ScanLine size={15} aria-hidden="true" /> Evidence over assumptions</span>
          </div>
        </section>

        <section className={styles.evidence} id="evidence" aria-labelledby="evidence-title">
          <div className={styles.evidenceHeading}>
            <div>
              <p className={styles.eyebrow}>THE OPERATING CONTEXT</p>
              <h2 id="evidence-title">
                The cost of a missed delivery is more than a missed scan.
              </h2>
            </div>
            <p className={styles.evidenceIntro}>
              The supplied pilot pack describes a workflow with low customer
              reach, repeat handling, and meaningful return-to-origin costs.
              RelayX is designed around that operational gap.
            </p>
          </div>

          <div className={styles.statGrid}>
            <article className={styles.statCard}>
              <strong>~35<span>%</span></strong>
              <p>Reported customer reach</p>
              <small>SUPPLIED PILOT BASELINE</small>
            </article>
            <article className={styles.statCard}>
              <strong>~18<span>%</span></strong>
              <p>COD first-attempt failure</p>
              <small>SUPPLIED PILOT CONTEXT</small>
            </article>
            <article className={styles.statCard}>
              <strong>2,000</strong>
              <p>NDR records referenced</p>
              <small>DATASET CONTEXT</small>
            </article>
            <article className={styles.statCard}>
              <strong>300</strong>
              <p>Labelled conversations</p>
              <small>EVALUATION SET CONTEXT</small>
            </article>
          </div>

          <p className={styles.sourceNote}>
            Source: supplied pilot pack v1.1 and project evidence register.
            These are reported baseline and dataset figures—not RelayX results,
            benchmark scores, or achieved business outcomes.
          </p>
        </section>

        <section className={styles.howItWorks} id="how-it-works" aria-labelledby="how-title">
          <div className={styles.sectionIntro}>
            <p className={styles.eyebrow}>A RECOVERY SYSTEM, NOT ANOTHER CHATBOT</p>
            <h2 id="how-title">
              From a missed attempt to a next step everyone can trust.
            </h2>
            <p>
              RelayX gives each handoff a clear owner, each consequential
              decision a policy check, and each outcome an evidence trail.
            </p>
          </div>

          <div className={styles.chapterGrid}>
            <article className={styles.chapterCard}>
              <div className={styles.chapterTop}>
                <span>01 / OPERATE</span>
                <Activity size={19} aria-hidden="true" />
              </div>
              <h3>See the whole exception.</h3>
              <p>
                Give the operations desk a focused view of the NDR reason,
                shipment context, customer conversation, and next safe step.
              </p>
              <div className={styles.chapterFoot}>
                <span className={styles.chapterDot} />
                One case. One working timeline.
              </div>
            </article>

            <article className={styles.chapterCard}>
              <div className={styles.chapterTop}>
                <span>02 / UNDERSTAND</span>
                <MessageCircle size={19} aria-hidden="true" />
              </div>
              <h3>Meet the customer in their language.</h3>
              <p>
                Structure the conversation across English, Hindi, Hinglish,
                and Tamil, while preserving the customer’s actual words and
                intent.
              </p>
              <div className={styles.chapterFoot}>
                <span className={styles.chapterDot} />
                Language-aware. Consent-led.
              </div>
            </article>

            <article className={styles.chapterCard}>
              <div className={styles.chapterTop}>
                <span>03 / VERIFY</span>
                <ShieldCheck size={19} aria-hidden="true" />
              </div>
              <h3>Make evidence earn the outcome.</h3>
              <p>
                Keep proposals, actions, dispatch attempts, and authoritative
                shipment confirmation distinct. Uncertainty stays visible.
              </p>
              <div className={styles.chapterFoot}>
                <span className={styles.chapterDot} />
                No blind retries. No invented rescues.
              </div>
            </article>
          </div>
        </section>

        <section className={styles.productStory} aria-labelledby="operations-title">
          <div className={styles.storyVisualWrap}>
            <div className={styles.manifestVisual}>
              <div className={styles.manifestTop}>
                <div>
                  <span className={styles.panelOverline}>NDR / WORK QUEUE</span>
                  <strong>Exception manifest</strong>
                </div>
                <span className={styles.manifestCount}>LOCAL PREVIEW</span>
              </div>
              <div className={styles.manifestColumns}>
                <span>CASE / REASON</span>
                <span>STATE</span>
                <span>NEXT STEP</span>
              </div>
              <div className={styles.manifestRow}>
                <span className={styles.manifestCase}>
                  <b>DEMO-1042</b>
                  <small>Customer unavailable</small>
                </span>
                <span className={styles.manifestState}><i /> Needs confirmation</span>
                <span className={styles.manifestAction}>Review <ArrowUpRight size={12} /></span>
              </div>
              <div className={styles.manifestRow}>
                <span className={styles.manifestCase}>
                  <b>DEMO-1048</b>
                  <small>Address clarification</small>
                </span>
                <span className={styles.manifestState}><i /> Human review</span>
                <span className={styles.manifestAction}>Inspect <ArrowUpRight size={12} /></span>
              </div>
              <div className={styles.manifestRow}>
                <span className={styles.manifestCase}>
                  <b>DEMO-1051</b>
                  <small>Customer requested later</small>
                </span>
                <span className={styles.manifestState}><i /> Awaiting reply</span>
                <span className={styles.manifestAction}>Open <ArrowUpRight size={12} /></span>
              </div>
              <div className={styles.manifestFoot}>
                <span><span className={styles.smallGreenDot} /> Synthetic fixture rows</span>
                <span>Operational totals: not yet known</span>
              </div>
            </div>
            <div className={styles.visualCaption}>
              <span>FIG. 02</span>
              <span>MANIFEST VIEW / SYNTHETIC RECORDS</span>
            </div>
          </div>

          <div className={styles.storyCopy}>
            <p className={styles.storyNumber}>01 <span>OPERATIONS WORKSPACE</span></p>
            <h2 id="operations-title">
              Less searching. More control over the next move.
            </h2>
            <p>
              The desk should not have to stitch together a shipment note, a
              customer message, and an action log. RelayX puts the exception
              and its evidence in one place, with human takeover when the
              situation is unclear.
            </p>
            <ul className={styles.storyChecks}>
              <li><Check size={15} aria-hidden="true" /> NDR reason and case context at a glance</li>
              <li><Check size={15} aria-hidden="true" /> Clear ownership and review states</li>
              <li><Check size={15} aria-hidden="true" /> Timeline entries with source and provenance</li>
            </ul>
            <Link className={styles.textLink} href="/dashboard">
              Explore operations <ArrowUpRight size={16} aria-hidden="true" />
            </Link>
          </div>
        </section>

        <section className={styles.productStoryReverse} aria-labelledby="conversation-title">
          <div className={styles.storyCopy}>
            <p className={styles.storyNumber}>02 <span>CUSTOMER CONVERSATION</span></p>
            <h2 id="conversation-title">
              A better conversation starts with being understood.
            </h2>
            <p>
              Customers should be able to explain what happened in familiar
              language. RelayX structures the response, checks what is
              permitted, and asks for explicit approval before a consequential
              action can be created.
            </p>
            <ul className={styles.storyChecks}>
              <li><Check size={15} aria-hidden="true" /> English, Hindi, Hinglish, and Tamil preview</li>
              <li><Check size={15} aria-hidden="true" /> Clear proposal before confirmation</li>
              <li><Check size={15} aria-hidden="true" /> STOP and human support remain visible paths</li>
            </ul>
            <Link className={styles.textLink} href="/chat">
              Try customer chat <ArrowUpRight size={16} aria-hidden="true" />
            </Link>
          </div>

          <div className={styles.storyVisualWrap}>
            <div className={styles.conversationVisual}>
              <div className={styles.conversationHeader}>
                <span className={styles.conversationAvatar}>R</span>
                <span>
                  <strong>RelayX delivery support</strong>
                  <small>ILLUSTRATIVE CUSTOMER PREVIEW</small>
                </span>
                <span className={styles.conversationSecure}>
                  <ShieldCheck size={14} aria-hidden="true" />
                  Private session
                </span>
              </div>
              <div className={styles.chatDate}>SYNTHETIC CONVERSATION</div>
              <div className={styles.chatBubbleAgent}>
                Hello. We could not complete your delivery. What would work
                best for you?
                <small>RelayX · sample message</small>
              </div>
              <div className={styles.chatBubbleCustomer}>
                Please try again tomorrow morning.
                <small>Customer · sample message</small>
              </div>
              <div className={styles.proposalPreview}>
                <div className={styles.proposalHeading}>
                  <span><ClipboardList size={14} aria-hidden="true" /> PROPOSED NEXT STEP</span>
                  <span className={styles.proposalPending}>NOT CONFIRMED</span>
                </div>
                <strong>Delivery reattempt request</strong>
                <p>Tomorrow morning · subject to policy and carrier availability</p>
                <div className={styles.proposalAction}>
                  <span>Explicit customer approval required</span>
                  <span className={styles.proposalLock}><ShieldCheck size={13} aria-hidden="true" /> Locked</span>
                </div>
              </div>
            </div>
            <div className={styles.visualCaption}>
              <span>FIG. 03</span>
              <span>CONVERSATION / SAMPLE CONTENT</span>
            </div>
          </div>
        </section>

        <section className={styles.proofSection} id="trust" aria-labelledby="proof-title">
          <div className={styles.proofCopy}>
            <p className={styles.storyNumber}>03 <span>TRUST &amp; EXECUTION</span></p>
            <h2 id="proof-title">
              A green tick is not the same as a delivered parcel.
            </h2>
            <p>
              A language model can help understand a message. It cannot grant
              permission, bypass policy, or decide that a shipment was
              recovered. RelayX separates intent, authorization, execution,
              and trusted carrier evidence.
            </p>
            <Link className={styles.textLink} href="/queue">
              See the case queue <ArrowUpRight size={16} aria-hidden="true" />
            </Link>
          </div>

          <div className={styles.proofDiagram} aria-label="RelayX controlled action flow">
            <div className={styles.proofDiagramHead}>
              <span>THE CONTROLLED RECOVERY PATH</span>
              <span>TRUST BOUNDARY / 01</span>
            </div>
            <div className={styles.proofSteps}>
              <div className={styles.proofStep}>
                <span className={styles.proofStepIcon}><MessageCircle size={16} /></span>
                <span><strong>Interpret</strong><small>Structured customer intent</small></span>
                <span className={styles.proofStepTag}>INPUT</span>
              </div>
              <div className={styles.proofConnector} />
              <div className={styles.proofStep}>
                <span className={styles.proofStepIcon}><ShieldCheck size={16} /></span>
                <span><strong>Validate</strong><small>Deterministic policy and consent</small></span>
                <span className={styles.proofStepTag}>GATE</span>
              </div>
              <div className={styles.proofConnector} />
              <div className={styles.proofStep}>
                <span className={styles.proofStepIcon}><ClipboardList size={16} /></span>
                <span><strong>Persist</strong><small>Action and outbox intent</small></span>
                <span className={styles.proofStepTag}>DURABLE</span>
              </div>
              <div className={styles.proofConnector} />
              <div className={styles.proofStep}>
                <span className={styles.proofStepIcon}><Truck size={16} /></span>
                <span><strong>Verify</strong><small>Authoritative TMS evidence</small></span>
                <span className={styles.proofStepTag}>PROOF</span>
              </div>
            </div>
            <div className={styles.proofOutcome}>
              <span className={styles.outcomeSignal}><Clock3 size={15} /> UNKNOWN UNTIL VERIFIED</span>
              <p>Timeouts and ambiguous responses stay visible for human review. They never become success by assumption.</p>
            </div>
          </div>
        </section>

        <section className={styles.destinations} id="explore" tabIndex={-1} aria-labelledby="explore-title">
          <div className={styles.destinationsHeading}>
            <div>
              <p className={styles.eyebrow}>STEP INSIDE RELAYX</p>
              <h2 id="explore-title">Explore the product.</h2>
            </div>
            <p>Choose the view that matches the question you want to answer.</p>
          </div>

          <div className={styles.destinationGrid}>
            <Link className={styles.destinationCard} href="/dashboard">
              <span className={styles.destinationIcon}><Activity size={19} aria-hidden="true" /></span>
              <span className={styles.destinationTag}>OPERATIONS</span>
              <strong>Operations overview</strong>
              <p>See the workspace, sample case view, and evidence-aware metric states.</p>
              <span className={styles.destinationAction}>Open dashboard <ArrowRight size={15} aria-hidden="true" /></span>
            </Link>

            <Link className={styles.destinationCard} href="/queue">
              <span className={styles.destinationIcon}><ClipboardList size={19} aria-hidden="true" /></span>
              <span className={styles.destinationTag}>CASE MANAGEMENT</span>
              <strong>NDR queue</strong>
              <p>Browse synthetic exceptions and inspect the case-level recovery context.</p>
              <span className={styles.destinationAction}>Browse the queue <ArrowRight size={15} aria-hidden="true" /></span>
            </Link>

            <Link className={styles.destinationCard} href="/chat">
              <span className={styles.destinationIcon}><MessageCircle size={19} aria-hidden="true" /></span>
              <span className={styles.destinationTag}>CUSTOMER EXPERIENCE</span>
              <strong>Customer chat</strong>
              <p>Try the sample customer journey and see how consent stays explicit.</p>
              <span className={styles.destinationAction}>Try the chat <ArrowRight size={15} aria-hidden="true" /></span>
            </Link>
          </div>
        </section>

        <section className={styles.finalCta} aria-labelledby="final-title">
          <div className={styles.finalCtaPattern} aria-hidden="true" />
          <div>
            <p className={styles.finalEyebrow}>RELAYX / LAST-MILE EXCEPTION CONTROL ROOM</p>
            <h2 id="final-title">Make every recovery accountable.</h2>
            <p>
              Better customer conversations. Safer operational decisions.
              Outcomes grounded in evidence.
            </p>
          </div>
          <div className={styles.finalActions}>
            <Link className={styles.finalPrimary} href="/dashboard">
              Enter the workspace <ArrowUpRight size={16} aria-hidden="true" />
            </Link>
            <span>Preview only · no live carrier actions</span>
          </div>
        </section>
      </div>

      <footer className={styles.footer}>
        <div className={styles.container}>
          <div className={styles.footerBrand}>
            <Link className={styles.brand} href="/" aria-label="RelayX home">
              <span className={styles.brandMark}>
                <Activity size={17} aria-hidden="true" />
              </span>
              <span className={styles.brandName}>relay<span>x</span></span>
            </Link>
            <p>Delivery recovery, with clear evidence and accountable decisions.</p>
          </div>
          <div className={styles.footerLinks}>
            <Link href="/dashboard">Operations</Link>
            <Link href="/queue">NDR queue</Link>
            <Link href="/chat">Customer chat</Link>
          </div>
          <div className={styles.footerMeta}>
            <span>{localJudgeDemo ? "LOCAL JUDGE DEMO" : "SYNTHETIC PREVIEW"}</span>
            <small>Customer confirmation is not carrier acceptance.</small>
          </div>
        </div>
      </footer>
    </main>
  );
}
