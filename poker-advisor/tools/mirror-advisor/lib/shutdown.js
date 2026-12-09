// Runs `fn` once when the program ends however it ends: normal exit, Ctrl+C, kill, or the Terminal window being closed (SIGHUP).
const SIGNALS = ['SIGINT', 'SIGTERM', 'SIGHUP'];

function onShutdown(fn, proc = process) {
  let done = false;
  const once = () => { if (!done) { done = true; fn(); } };
  proc.on('exit', once);
  for (const sig of SIGNALS) proc.once(sig, () => { once(); proc.exit(0); });
}

module.exports = {onShutdown, SIGNALS};
