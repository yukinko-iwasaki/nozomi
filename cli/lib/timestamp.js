let OTS = null;
let loadError = null;

function load() {
  if (OTS || loadError) return;
  try {
    OTS = require('javascript-opentimestamps');
  } catch (err) {
    loadError = err;
  }
}

function ensure() {
  load();
  if (OTS) return OTS;
  throw new Error(
    'javascript-opentimestamps is not installed. Run `npm install` in the cli/ directory, ' +
      'or pass --no-timestamp to skip timestamping.',
  );
}

function detachedFor(ots, bytes) {
  return ots.DetachedTimestampFile.fromBytes(new ots.Ops.OpSHA256(), bytes);
}

async function stamp(bytes) {
  const ots = ensure();
  const detached = detachedFor(ots, bytes);
  await ots.stamp(detached);
  return Buffer.from(detached.serializeToBytes());
}

async function verify(bytes, otsBytes) {
  const ots = ensure();
  const detachedOts = ots.DetachedTimestampFile.deserialize(otsBytes);
  const detachedFile = detachedFor(ots, bytes);
  return ots.verify(detachedOts, detachedFile);
}

async function upgrade(otsBytes) {
  const ots = ensure();
  const detached = ots.DetachedTimestampFile.deserialize(otsBytes);
  const changed = await ots.upgrade(detached);
  return { changed, bytes: Buffer.from(detached.serializeToBytes()) };
}

module.exports = { stamp, verify, upgrade };
