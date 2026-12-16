export const UPLINK_PORT = 2;
export const DOWNLINK_PORT = 2;
const STATUS_LENGTH = 2;

const PANEL_STEP_MV = 100;
const PANEL_CODE_MAX = 125;
const PANEL_CODE_NODATA = 127;

const BATTERY_OFFSET_MV = 5000;
const BATTERY_STEP_MV = 50;
const BATTERY_CODE_MAX = 60;
const BATTERY_CODE_NODATA = 63;

export const EGGS_MAX = 10;
const NEST_CODE_BROODY = 11;
const NEST_CODE_UNCALIBRATED = 12;
const NEST_CODE_UNTARED = 13;
const NEST_CODE_FAULT = 14;
const NEST_CODE_NODATA = 15;

export const DOOR_STATES = ['closed', 'open', 'fault', 'unknown'];
export const NEST_STATES = ['ok', 'broody', 'uncalibrated', 'fault', 'offline', 'untared'];

export const COMMANDS = {
  systemOn: 0x01,
  systemOff: 0x02,
  doorOpen: 0x04,
  doorClose: 0x08,
  block: 0x10,
  unblock: 0x20
};

export const NEST_COMMANDS = {
  tare: 0x01,
  calibrate: 0x02
};

const NESTS_PER_BYTE = 4;
export const SEQUENCE_MAX = 255;
export const STAMP_MASK = 0xffffff;

export const EXCLUSIVE_PAIRS = [
  ['systemOn', 'systemOff'],
  ['doorOpen', 'doorClose'],
  ['block', 'unblock'],
  ['tare', 'calibrate']
];

export const isNestCommand = (name) => Object.hasOwn(NEST_COMMANDS, name);
const isCommand = (name) => Object.hasOwn(COMMANDS, name) || isNestCommand(name);

function decodeNest(code) {
  if (code <= EGGS_MAX) return { eggs: code, state: 'ok' };
  if (code === NEST_CODE_BROODY) return { eggs: null, state: 'broody' };
  if (code === NEST_CODE_UNCALIBRATED) return { eggs: null, state: 'uncalibrated' };
  if (code === NEST_CODE_UNTARED) return { eggs: null, state: 'untared' };
  if (code === NEST_CODE_FAULT) return { eggs: null, state: 'fault' };
  return { eggs: null, state: 'offline' };
}

function nestCode(bytes, index) {
  const byte = bytes[STATUS_LENGTH + (index >> 1)];
  if (byte === undefined) return NEST_CODE_NODATA;
  return index % 2 === 0 ? byte >> 4 : byte & 0x0f;
}

export function decodeUplink(bytes, nestCount) {
  if (!(bytes instanceof Uint8Array) || bytes.length < STATUS_LENGTH) {
    throw new Error(`payload must be at least ${STATUS_LENGTH} bytes, got ${bytes?.length ?? 0}`);
  }

  const panelCode = bytes[0] >> 1;
  const batteryCode = bytes[1] >> 2;
  const doorCode = bytes[1] & 0x03;

  return {
    panelMv: panelCode === PANEL_CODE_NODATA ? null : panelCode * PANEL_STEP_MV,
    panelSaturated: panelCode === PANEL_CODE_MAX,
    batteryMv: batteryCode === BATTERY_CODE_NODATA
      ? null
      : BATTERY_OFFSET_MV + batteryCode * BATTERY_STEP_MV,
    batterySaturated: batteryCode === BATTERY_CODE_MAX,
    batteryCritical: (bytes[0] & 0x01) === 0x01,
    door: DOOR_STATES[doorCode],
    nests: bytes.length > STATUS_LENGTH
      ? Array.from({ length: nestCount }, (_, index) => decodeNest(nestCode(bytes, index)))
      : null
  };
}

export function nestTargets(names, nests) {
  const nestNames = Array.isArray(names) ? [...new Set(names.filter(isNestCommand))] : [];
  if (nestNames.length === 0) return null;
  if (nestNames.length > 1) {
    throw new Error(`příkazy ${nestNames.join(' a ')} se navzájem ruší, kurník by je ignoroval`);
  }
  if (!Array.isArray(nests) || nests.length === 0) {
    throw new Error('vyberte aspoň jedno hnízdo');
  }
  return { [nestNames[0]]: [...new Set(nests)].sort((a, b) => a - b) };
}

export function encodeDownlink(names, targets, nestCount, sequence = 0, stamp = 0) {
  if (!Array.isArray(names) || names.length === 0) {
    throw new Error('je potřeba alespoň jeden příkaz');
  }

  const unknown = names.filter((name) => !isCommand(name));
  if (unknown.length > 0) {
    throw new Error(`neznámý příkaz: ${unknown.join(', ')}`);
  }

  for (const [a, b] of EXCLUSIVE_PAIRS) {
    if (isNestCommand(a)) continue;
    if (names.includes(a) && names.includes(b)) {
      throw new Error(`příkazy ${a} a ${b} se navzájem ruší, kurník by je ignoroval`);
    }
  }

  if (!Number.isInteger(sequence) || sequence < 0 || sequence > SEQUENCE_MAX) {
    throw new Error(`pořadové číslo příkazu musí být od 0 do ${SEQUENCE_MAX}`);
  }
  if (!Number.isInteger(stamp) || stamp < 0 || stamp > STAMP_MASK) {
    throw new Error(`čas zařazení příkazu musí být od 0 do ${STAMP_MASK}`);
  }

  const byte = names.reduce((acc, name) => acc | (COMMANDS[name] ?? 0), 0);
  const header = [byte, sequence, (stamp >> 16) & 0xff, (stamp >> 8) & 0xff, stamp & 0xff];
  const nestNames = [...new Set(names.filter(isNestCommand))];

  if (nestNames.length === 0) return Uint8Array.from(header);

  const owners = new Map();
  for (const name of nestNames) {
    const nests = targets?.[name];
    if (!Array.isArray(nests) || nests.length === 0) {
      throw new Error('vyberte aspoň jedno hnízdo');
    }
    for (const nest of nests) {
      if (!Number.isInteger(nest) || nest < 1 || nest > nestCount) {
        throw new Error(`hnízdo musí být číslo od 1 do ${nestCount}`);
      }
      const owner = owners.get(nest);
      if (owner && owner !== name) {
        throw new Error(`příkazy ${owner} a ${name} se u hnízda ${nest} navzájem ruší, kurník by je ignoroval`);
      }
      owners.set(nest, name);
    }
  }

  const bytes = new Uint8Array(header.length + Math.ceil(Math.max(...owners.keys()) / NESTS_PER_BYTE));
  bytes.set(header);
  for (const [nest, name] of owners) {
    const index = nest - 1;
    bytes[header.length + Math.floor(index / NESTS_PER_BYTE)] |= NEST_COMMANDS[name] << (2 * (index % NESTS_PER_BYTE));
  }
  return bytes;
}
