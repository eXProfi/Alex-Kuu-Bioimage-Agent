import { describe, expect, it } from 'vitest';
import { encodeNpy, parseNpy } from './npy';

function npyBytes(descr: string, shape: [number, number], body: Uint8Array): ArrayBuffer {
  let header = `{'descr': '${descr}', 'fortran_order': False, 'shape': (${shape[0]}, ${shape[1]}), }`;
  header += ' '.repeat((64 - ((10 + header.length + 1) % 64)) % 64) + '\n';
  const out = new Uint8Array(10 + header.length + body.length);
  out.set([0x93, 0x4e, 0x55, 0x4d, 0x50, 0x59, 1, 0], 0);
  new DataView(out.buffer).setUint16(8, header.length, true);
  for (let i = 0; i < header.length; i += 1) out[10 + i] = header.charCodeAt(i);
  out.set(body, 10 + header.length);
  return out.buffer;
}

describe('.npy labels', () => {
  it('round-trips uint16 labels with a 64-byte aligned header', () => {
    const labels = { width: 3, height: 2, data: Uint32Array.from([0, 1, 2, 65535, 7, 0]) };
    const bytes = encodeNpy(labels);
    const headerLength = new DataView(bytes.buffer).getUint16(8, true);
    expect((10 + headerLength) % 64).toBe(0);
    expect(new TextDecoder().decode(bytes.subarray(10, 10 + headerLength))).toContain("'descr': '<u2'");
    expect(bytes.length).toBe(10 + headerLength + 12);
    const back = parseNpy(bytes.slice().buffer);
    expect(back.width).toBe(3);
    expect(back.height).toBe(2);
    expect([...back.data]).toEqual([...labels.data]);
  });

  it('widens to uint32 when a label exceeds 65535', () => {
    const labels = { width: 2, height: 1, data: Uint32Array.from([65536, 4294967295]) };
    const bytes = encodeNpy(labels);
    expect(new TextDecoder().decode(bytes.subarray(0, 80))).toContain("'<u4'");
    expect([...parseNpy(bytes.slice().buffer).data]).toEqual([65536, 4294967295]);
  });

  it('reads uint8 files and rejects other dtypes and orders', () => {
    expect([...parseNpy(npyBytes('|u1', [1, 3], Uint8Array.from([0, 5, 9]))).data]).toEqual([0, 5, 9]);
    expect(() => parseNpy(npyBytes('<f4', [1, 1], new Uint8Array(4)))).toThrow(/dtype/);
    expect(() => parseNpy(new Uint8Array([1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11]).buffer)).toThrow(/npy/);
  });
});
