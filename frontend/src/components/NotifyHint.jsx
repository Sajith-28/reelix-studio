/** Below a running job: the user may leave, and is told when it is done. */
import { useState } from 'react';
import { askToNotify, notifyState } from '../lib/notify';

export default function NotifyHint() {
  const [state, setState] = useState(notifyState);
  if (state === 'none') return <p className="text-sm text-slate-400">You can use other tabs meanwhile. This tab shows ✓ when your video is ready.</p>;
  if (state === 'granted') return <p className="text-sm text-slate-300">You can do other work meanwhile. Keep this tab open: you get a notification when your video is ready.</p>;
  if (state === 'denied') {
    return <p className="text-sm text-slate-400">Notifications are blocked for this site. To get one, click the icon left of the web address and allow notifications.</p>;
  }
  return (
    <button type="button" onClick={async () => setState(await askToNotify())}
      className="px-4 py-2 rounded-lg border border-emerald-500/50 bg-emerald-500/10 hover:bg-emerald-500/20 text-sm font-semibold text-emerald-200 cursor-pointer">
      Notify me when it is ready
    </button>
  );
}
