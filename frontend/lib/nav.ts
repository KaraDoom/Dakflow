/** Runs before the first paint, so a closed sidebar does not flash open. */
export const NAV_SCRIPT = `try{if(localStorage.getItem("dakflow-nav")==="closed")document.documentElement.dataset.nav="closed"}catch(e){}`;
