/**
 * NumPy `.npy` reading and writing for label planes (task_0011): the server
 * sends a run's labels as `.npy` (`<u2` or `<u4`, C order) and the label editor
 * saves its draft the same way, so values round-trip unchanged.
 */

export interface LabelArray {
  width: number;
  height: number;
  /** Row-major label values (0 = background). */
  data: Uint32Array;
}

const MAGIC = [0x93, 0x4e, 0x55, 0x4d, 0x50, 0x59]; // \x93NUMPY

/** Parses a 2-D unsigned-integer `.npy` file (format 1.0 or 2.0) into a Uint32 label array. */
export function parseNpy(buffer: ArrayBuffer): LabelArray {
  const bytes = new Uint8Array(buffer);
  if (bytes.length < 10 || MAGIC.some((v, i) => bytes[i] !== v)) throw new Error('Not a .npy file.');
  const major = bytes[6];
  const view = new DataView(buffer);
  const headerLength = major === 1 ? view.getUint16(8, true) : view.getUint32(8, true);
  const headerStart = major === 1 ? 10 : 12;
  const header = new TextDecoder('latin1').decode(bytes.subarray(headerStart, headerStart + headerLength));
  const descr = /'descr':\s*'([^']+)'/.exec(header)?.[1];
  const fortran = /'fortran_order':\s*(True|False)/.exec(header)?.[1];
  const shape = /'shape':\s*\((\d+),\s*(\d+),?\s*\)/.exec(header);
  if (!descr || !shape || fortran !== 'False') throw new Error('Unsupported .npy header: ' + header.trim());
  const height = Number(shape[1]);
  const width = Number(shape[2]);
  const offset = headerStart + headerLength;
  const count = width * height;
  const data = new Uint32Array(count);
  if (descr === '<u2' || descr === '|u2') {
    for (let i = 0; i < count; i += 1) data[i] = view.getUint16(offset + 2 * i, true);
  } else if (descr === '<u4') {
    for (let i = 0; i < count; i += 1) data[i] = view.getUint32(offset + 4 * i, true);
  } else if (descr === '|u1') {
    data.set(bytes.subarray(offset, offset + count));
  } else {
    throw new Error(`Unsupported label dtype ${descr}.`);
  }
  return { width, height, data };
}

/** Encodes labels as a `.npy` file: `<u2` when every value fits, otherwise `<u4` (the server's storage rule). */
export function encodeNpy(labels: LabelArray): Uint8Array {
  let top = 0;
  for (let i = 0; i < labels.data.length; i += 1) if (labels.data[i]! > top) top = labels.data[i]!;
  const wide = top > 0xffff;
  const descr = wide ? '<u4' : '<u2';
  let header = `{'descr': '${descr}', 'fortran_order': False, 'shape': (${labels.height}, ${labels.width}), }`;
  const unpadded = 10 + header.length + 1;
  header += ' '.repeat((64 - (unpadded % 64)) % 64) + '\n';
  const itemSize = wide ? 4 : 2;
  const out = new Uint8Array(10 + header.length + labels.data.length * itemSize);
  out.set(MAGIC, 0);
  out[6] = 1;
  out[7] = 0;
  const view = new DataView(out.buffer);
  view.setUint16(8, header.length, true);
  for (let i = 0; i < header.length; i += 1) out[10 + i] = header.charCodeAt(i);
  const offset = 10 + header.length;
  for (let i = 0; i < labels.data.length; i += 1) {
    if (wide) view.setUint32(offset + 4 * i, labels.data[i]!, true);
    else view.setUint16(offset + 2 * i, labels.data[i]!, true);
  }
  return out;
}
