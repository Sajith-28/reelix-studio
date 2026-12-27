/** REELIX — the two addresses of the site. Whoever was editing in this tab comes back to the studio, also from an old bookmark. */
export const STUDIO = '/studio';
export const inStudio = () => window.location.pathname.replace(/\/$/, '') === STUDIO;
export const goHome = () => { window.history.pushState(null, '', '/'); window.dispatchEvent(new PopStateEvent('popstate')); };
