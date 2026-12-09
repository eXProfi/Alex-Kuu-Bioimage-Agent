# Measure, isolate, improve, prove

This adapts the Claude donor's performance workflow and pattern/checklist detail
for native and web products. Read the affected sections. An explicit SLO, observed
regression, representative load or profile justifies work; speculation does not.

## Freeze the measurement before changing code

Name the user-visible metric and acceptance, baseline command, input/cardinality,
hardware, network, build configuration, cold/warm state and fixed sample/request
or time budget. Use the relevant real consumer. Reuse evidence before inventing
another harness. Synthetic runs support reproducibility; authorized field/RUM
data supports real-user claims. A local benchmark is not proof of population
benefit. No user-research or external service gate is added to an ordinary fix.

Trace the symptom: input delay needs an interaction/main-thread trace; slow first
response needs DNS/connection/TLS/server breakdown; high latency needs dependency
timing; memory growth needs heap/allocation/lifetime evidence; slow reads need a
representative query plan. CPU-heavy parsing and pathological regex work need a
CPU profile and bounded-input analysis. A visible symptom suggests a probe, not a
confirmed cause.

For web work whose contract adopts these criteria, donor reference thresholds
were LCP good ≤2.5 s / poor >4 s, INP good ≤200 ms / poor >500 ms, and CLS good
≤0.1 / poor >0.25. They are conditional web criteria, not native or template-wide
SLOs; confirm the supported current standard and actual population before a
conformance claim. An 800 ms TTFB, 50 ms long task, 200 KB bundle or 200 ms API
response can be a diagnostic example, never an invented universal requirement.

## One hypothesis, comparable before/after evidence

Fix the measured cause alone. Repeat the original command, conditions, warm/cold
state and budget. Estimate run-to-run variance; a 3% movement within ±5% noise is
inconclusive. Independent candidates need separate attribution before combining
them. Retain an attempt ledger in existing task/evidence: idea, baseline, result,
variance, keep/remove decision and cause.

Keep a change when it exceeds the predefined useful threshold and due correctness
checks pass. A neutral, worse or behavior-breaking optimization does not earn
permanent complexity; remove only your experiment or choose another justified
route. Classify failed tests using the current invariant before deciding. Never
win by skipping required validation/work, weakening freshness or dropping output.
Any commit/publication remains subject to current authorization.

## Query plans, indexes and pools

Find N+1 query behavior and fetch needed relationships in one suitable query or
batch. Bound data fetching with stable ordering/pagination appropriate to the
contract. Compare actual/estimated rows, scans, sorts and runtime before and after.
A sequential scan may be correct for a dominant low-selectivity value. Large
estimate errors suggest stale statistics, not automatically a missing index.
An extra sort may indicate that the index lacks the required ordering.

Choose index shape from the engine and real predicate/order: equality and range
relationships, partial indexes for rare subsets, expression indexes for computed
predicates, appropriate full-text/trigram facilities for leading-wildcard search,
and covering indexes for observed hot reads. Measure write/storage cost and remove
only confirmed unused/ineffective additions. Plans can execute writes; use the
authorized disposable engine fixture from database-engineering.

Use the established single connection-lifecycle owner rather than a pool per
request/module. Check held connections, leaked clients, long transactions and
wait time before increasing capacity. Bound waits. Across instances, total pool
capacity must fit the database's real ceiling; unbounded autoscaling may require
justified multiplexing. A bigger pool can merely relocate the queue.

## Cache correctness before cache speed

Cache only measured expensive work with a useful read/write ratio. Pick the
smallest layer: in-process copies can drift; shared caches add service/network
cost; public edge caches are hard to recall. Include every result-changing input
in identity, such as tenant, viewer, locale, permissions and feature state.
Protect access before lookup and response; a cache cannot become an auth bypass.

Choose an intentional invalidation/consistency strategy: bounded TTL, write/event
invalidation, or versioned keys. State acceptable staleness and eviction/memory
limits; observe hit rate and cost. Cache-aside loads on a miss, read-through
centralizes loading, write-through adds synchronous write cost, and write-behind
creates a durability/loss window that needs a real guarantee. Writing cache and
origin is not automatically atomic. Do not cache data whose staleness breaks the
current contract, such as authoritative permissions or checkout balances.

For negative caching, distinguish a stable not-found result from an origin error;
never turn a temporary failure into a cached absence. Use a suitably shorter
negative lifetime so new records become visible. Prevent hot-key stampedes with
one in-flight recomputation, bounded coalescing or allowed stale-while-revalidate;
cross-instance coordination must match the actual shared boundary. Do not add a
distributed lock or cache service to solve a local problem without evidence.

## Rendering, resources and the main thread

Inspect actual layout/paint/interaction traces. Batch layout reads and writes;
remove forced repeated layout, unnecessary whole-surface redraws and leaked
listeners/timers/references. Chunk long work with supported scheduling, offload
appropriate computation only when its boundary/transfer cost is justified, and
keep input immediate. Virtualize measured large lists while preserving scroll,
selection, focus and accessibility. Use offscreen containment only when layout
semantics remain correct.

For web assets, preserve intrinsic image/aspect dimensions, responsive sources
and suitable formats. Prioritize actual LCP content; do not lazy-load the hero.
Load offscreen assets lazily where useful. Optimize real critical CSS/scripts
and rare heavy features with supported splitting/tree shaking; do not churn
imports or memoize everything without a profile. Preserve first-frame style and
required localized glyphs while tuning font loading, subsets, fallback metrics
and caching. Existing native/system fonts may be sufficient.

Inspect dependency payloads, third-party scripts, redirects, compression and
connection reuse from evidence. Preconnect/CDN/proxy/scaling are conditional
solutions, not mandatory infrastructure. Honor security/session caching rules;
performance advice never permits caching protected data or removing safe headers.
Use appropriate animation properties and reduced motion while preserving the
actual task and temporal state.

## Guard the proved metric and stop

Keep a stable synthetic regression budget when meaningful, tolerant of normal
noise. If real-user evidence is required and available, monitor the corresponding
field metric and its attribution; rolling aggregate windows are confirmation,
not immediate incident proof. A fired guard starts a new baseline/probe, not the
automatic reapplication of an old optimization. Report actual before/after
numbers, environment, variance, correctness proof and limits. Stop at scoped
acceptance rather than optimize every available metric.
