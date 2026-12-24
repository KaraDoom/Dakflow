export const DEMO = process.env.NEXT_PUBLIC_DEMO === "1";

/** Address of a file from the API. The sample version has no API, so it uses fixed example files. */
export function fileUrl(path: string): string {
  if (!DEMO) return `/api${path}`;
  if (path.includes("pdf")) return "/demo/invoice.pdf";
  return path.includes("image") ? "/demo/invitation.jpg" : "/demo/example.csv";
}
