/** The mark: a C that is also an envelope, left open because something is on its way. app/icon.svg is the same drawing. */
export function Mark({ size = 26 }: { size?: number }) {
  return <svg className="mark" viewBox="0 0 32 32" width={size} height={size} fill="none" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d="M28 25.5H9a5 5 0 0 1-5-5v-9a5 5 0 0 1 5-5h19" stroke="currentColor" /><path className="mark__flap" d="M10.5 12.5 18 18.5 28 10.5" stroke="currentColor" /></svg>;
}
export const Logo = ({ name = "Clivoy" }: { name?: string }) => <><Mark /><span>{name}</span></>;
