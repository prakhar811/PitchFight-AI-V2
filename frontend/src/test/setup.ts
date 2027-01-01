import '@testing-library/jest-dom/vitest'

// jsdom doesn't implement matchMedia — several components query
// prefers-reduced-motion (CountUpNumber, etc.), so provide a minimal stub
// rather than letting every test that renders them crash.
if (!window.matchMedia) {
  window.matchMedia = (query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addListener: () => {},
    removeListener: () => {},
    addEventListener: () => {},
    removeEventListener: () => {},
    dispatchEvent: () => false,
  })
}
