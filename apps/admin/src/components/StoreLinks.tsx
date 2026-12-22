import { storeLinks } from '@/lib/env';

/** App Store / Google Play links, shown only for the stores configured in the environment. */
export function StoreLinks() {
  const { appStore, playStore } = storeLinks();
  if (!appStore && !playStore) {
    return <p className="muted">CookCircle is coming soon to the App Store and Google Play.</p>;
  }
  return (
    <ul className="actions" role="list" aria-label="Get the app">
      {appStore ? (
        <li>
          <a className="button" href={appStore} rel="noopener noreferrer">
            Download on the App Store
          </a>
        </li>
      ) : null}
      {playStore ? (
        <li>
          <a className="button" href={playStore} rel="noopener noreferrer">
            Get it on Google Play
          </a>
        </li>
      ) : null}
    </ul>
  );
}
