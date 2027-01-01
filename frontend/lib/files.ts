export const DEMO = process.env.NEXT_PUBLIC_DEMO === "1";

/** Address of a file from the API. The sample version has no API, so pictures come from this browser
 *  and a PDF is the invoice page, which can be printed or saved as a PDF. */
export function fileUrl(path: string): string {
  if (!DEMO) return `/api${path}`;
  const pdf = path.match(/invoices\/([^/]+)\/pdf/);
  if (pdf) return `/i/${pdf[1]}`;
  const page = path.match(/proposals\/.+\/pages\/(\d+)/);
  if (page) return `/demo/proposal-${page[1]}.jpg`; // every uploaded file shows the same made-up pages
  if (/proposals\/.+\/pdf/.test(path)) return "/demo/proposal.pdf";
  if (path.includes("/csv/")) return "/demo/invoices.csv";
  const saved = typeof localStorage === "undefined" ? null : localStorage.getItem(pictureKey(path));
  return saved ?? "/demo/invitation.jpg";
}
export const pictureKey = (path: string) => `dakflow-picture:${path.match(/invitations\/([^/]+)/)?.[1] ?? "logo"}`;

/** The guest list as a file, for the sample version only. */
export function guestFile(id: string, rows: { name: string; contact: string; answer: string; guests: number }[]): string {
  if (!DEMO) return fileUrl(`/invitations/${id}/guests.csv`);
  const cell = (v: unknown) => `"${String(v).replaceAll('"', '""')}"`;
  return "data:text/csv;charset=utf-8," + encodeURIComponent(["Name,Phone or email,Answer,Guests", ...rows.map((r) => [r.name, r.contact, r.answer, r.guests].map(cell).join(","))].join("\r\n"));
}
