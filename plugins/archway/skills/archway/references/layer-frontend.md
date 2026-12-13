# Frontend layer

## Contents
1. Rendering strategy
2. Application shape: SPA, BFF, micro-frontends
3. State and data fetching
4. Performance budgets
5. Accessibility and i18n
6. Frontend security
7. Design system and code structure
8. Observability
9. Mobile notes
10. LLD checklist

## 1. Rendering strategy

| Strategy | Choose when |
|---|---|
| Static (SSG) + CDN | Marketing and docs pages; content changes on publish |
| Incremental / on-demand revalidation | Large catalogues that change occasionally |
| Server rendering (SSR, streaming) | SEO plus personalised content, fast first paint on slow devices |
| Client-side SPA | Authenticated, highly interactive apps (consoles, editors) where SEO doesn't matter |
| Islands / partial hydration | Mostly static pages with a few interactive parts |
| React Server Components | Data-heavy pages where shipping less JS matters; the team accepts framework coupling |

Streaming chat or agent UIs use SSE or WebSockets through a BFF, render tokens
incrementally, and have cancel/stop controls.

## 2. Application shape

- **BFF (backend for frontend)**: recommended for authenticated web apps. It holds OAuth tokens server-side and gives the browser an httpOnly, Secure, SameSite cookie. It aggregates backend calls into UI-shaped responses and is owned by the frontend team.
- **Micro-frontends**: only when several teams must deploy UI parts independently. They cost duplicated dependencies, consistency drift, and performance. Use Module Federation or route-level splitting with a shared design system and a contract for shared state (URL plus events, not a shared store).
- **Monorepo** (Nx, Turborepo, pnpm workspaces) for web, BFF and shared types/contracts.

## 3. State and data fetching

- **Server state** (data from APIs) belongs in a query cache (TanStack Query, SWR, RTK Query, framework loaders) with caching, revalidation and optimistic updates.
- **UI state** stays local to components, and global only when truly shared (Zustand or a small context).
- **URL state** holds filters, tabs and pagination, so links are shareable.
- Use types generated from OpenAPI or GraphQL schemas, so the contract is checked at compile time.
- Every async view handles loading, empty, error and partial states.

## 4. Performance budgets

Treat these as QAs with targets:
- Core Web Vitals at p75 field data: **LCP ≤ 2.5 s, INP ≤ 200 ms, CLS ≤ 0.1**
- JS budget per route (for example, ≤ 170 KB compressed for first load on mobile), enforced in CI (size-limit or Lighthouse CI)
- Images: modern formats, responsive `srcset`, lazy below the fold, explicit dimensions
- Fonts: subset, `font-display: swap`, preload the critical ones
- Caching: immutable hashed assets with long max-age, and HTML with short or no cache

## 5. Accessibility and i18n

- Target **WCAG 2.2 AA**: semantic HTML first, keyboard operable, visible focus, contrast ≥ 4.5:1, labelled controls, error messages linked to fields, reduced-motion support, and ARIA only where native semantics fall short. For streaming content, announce updates politely (`aria-live`).
- Automated checks (axe) in CI plus manual screen-reader passes on key flows.
- i18n: externalised strings, ICU message format, locale-aware dates and numbers, RTL readiness if relevant, and no text in images.

## 6. Frontend security

- **No tokens in localStorage or sessionStorage.** Use BFF cookies (httpOnly, Secure, SameSite=Lax/Strict) or, for pure SPAs, in-memory tokens with refresh via a secure cookie.
- **CSP**: nonce- or hash-based `script-src`, `object-src 'none'`, `base-uri 'none'`, `frame-ancestors` set; add **Trusted Types** to stop DOM XSS sinks.
- **CSRF**: SameSite cookies plus anti-CSRF token or origin checks for state-changing requests on cookie-authenticated APIs.
- **Output encoding** by the framework. Avoid `dangerouslySetInnerHTML`/`v-html`, and sanitise (DOMPurify) when HTML is unavoidable, including **LLM output rendered as markdown**.
- **SRI** on third-party scripts, and keep third parties to a minimum (each one has full page access).
- Security headers: HSTS, `X-Content-Type-Options: nosniff`, `Referrer-Policy`, `Permissions-Policy`.
- Dependency scanning and lockfiles, plus `npm ci` in builds.
- Client-side checks are UX only. Every rule is enforced again on the server.

## 7. Design system and code structure

- Use a design system with tokens (colour, spacing, type), accessible primitives (Radix, React Aria, or similar), and documented components (Storybook) with visual regression tests.
- Structure by **feature** (`features/orders/`, `features/chat/`) with shared `ui/`, `lib/` and `api/` layers. Features don't import each other's internals.

## 8. Observability

RUM for Core Web Vitals and JS errors (with source maps uploaded privately),
front-end traces propagated to the BFF (W3C traceparent), and product analytics
with consent management (GDPR/ePrivacy) and no PII in event payloads.

## 9. Mobile notes

Native (Swift/Kotlin) for platform-heavy features, cross-platform (React
Native, Flutter) for shared logic and team efficiency. Keep tokens in
Keychain/Keystore, use certificate pinning only with a rotation plan, design for
offline (local DB plus a sync conflict strategy), support forced app updates for
breaking API changes, and use the platform's secure biometric APIs.

## 10. LLD checklist (frontend)

- [ ] Rendering strategy per route, with reasons
- [ ] BFF endpoints and session model
- [ ] Route map, page components, and the feature module layout
- [ ] State: server cache keys, invalidation rules, local state
- [ ] Contracts: generated types source
- [ ] Performance budgets and how CI enforces them
- [ ] Accessibility plan and test method
- [ ] Security headers and CSP policy text
- [ ] Error, empty and loading states for every async view
- [ ] Telemetry events and consent handling
