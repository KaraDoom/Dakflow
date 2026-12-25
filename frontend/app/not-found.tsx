import Link from "@/components/link";

export default function NotFound() {
  return <main className="narrow"><h1>Page not found</h1><p>The address may be wrong, or the page has moved.</p>
    <div><Link className="btn btn--main" href="/">Go to the home page</Link></div></main>;
}
