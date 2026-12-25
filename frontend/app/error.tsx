"use client";
export default function Failed({ reset }: { reset: () => void }) {
  return <main className="narrow"><h1>This page could not load</h1><p>Something is wrong on our side. Wait a minute and try again.</p>
    <div><button type="button" className="btn btn--main" onClick={reset}>Try again</button></div></main>;
}
