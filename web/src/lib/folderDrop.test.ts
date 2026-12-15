import { describe, expect, it } from 'vitest';
import { LOCATE_MAX_FILES } from '../api/types';
import { FolderDropError, folderFromEntries, folderFromFileList, type DropEntry } from './folderDrop';

/** File and Directory Entries API doubles; readEntries hands out children in batches of two. */
function fileEntry(name: string, size: number) {
  return { isFile: true, isDirectory: false, name, file: (success: (file: File) => void) => success(new File([new Uint8Array(size)], name)) };
}

function dirEntry(name: string, children: DropEntry[], { fail = false } = {}) {
  return {
    isFile: false,
    isDirectory: true,
    name,
    createReader() {
      let offset = 0;
      return {
        readEntries(success: (entries: DropEntry[]) => void, failure?: (error: unknown) => void) {
          if (fail) {
            failure?.(new Error('NotReadableError'));
            return;
          }
          const batch = children.slice(offset, offset + 2);
          offset += batch.length;
          success(batch);
        },
      };
    },
  };
}

async function problem(promise: Promise<unknown>) {
  const error = await promise.then(() => null, (reason: unknown) => reason);
  expect(error).toBeInstanceOf(FolderDropError);
  return (error as FolderDropError).problem;
}

describe('folderFromEntries', () => {
  it('collects relative paths and sizes across nested folders and batches', async () => {
    const root = dirEntry('plate', [
      fileEntry('A01.tif', 10),
      fileEntry('A02.tif', 11),
      dirEntry('meta', [fileEntry('plate.xml', 3)]),
      fileEntry('A03.tif', 12),
    ]);
    const listing = await folderFromEntries([root]);
    expect(listing.name).toBe('plate');
    expect(listing.files).toEqual([
      { path: 'A01.tif', size: 10 },
      { path: 'A02.tif', size: 11 },
      { path: 'A03.tif', size: 12 },
      { path: 'meta/plate.xml', size: 3 },
    ]);
  });

  it('explains drops that are not exactly one readable folder with files', async () => {
    expect(await problem(folderFromEntries([fileEntry('a.tif', 1)]))).toBe('not_folder');
    expect(await problem(folderFromEntries([]))).toBe('not_folder');
    expect(await problem(folderFromEntries([dirEntry('a', [fileEntry('x', 1)]), dirEntry('b', [])]))).toBe('several');
    expect(await problem(folderFromEntries([dirEntry('empty', [dirEntry('sub', [])])]))).toBe('empty');
    expect(await problem(folderFromEntries([dirEntry('locked', [], { fail: true })]))).toBe('unreadable');
  });

  it('stops at the request bound instead of listing a huge folder', async () => {
    const files = Array.from({ length: LOCATE_MAX_FILES + 1 }, (_, i) => fileEntry(`f${i}.tif`, 1));
    expect(await problem(folderFromEntries([dirEntry('huge', files)]))).toBe('too_many');
  });
});

describe('folderFromFileList', () => {
  function picked(relative: string, size: number): File {
    const file = new File([new Uint8Array(size)], relative.split('/').at(-1) ?? relative);
    Object.defineProperty(file, 'webkitRelativePath', { value: relative });
    return file;
  }

  it('turns a directory-picker selection into the folder name and its listing', () => {
    expect(folderFromFileList([picked('plate/A01.tif', 4), picked('plate/meta/plate.xml', 2)])).toEqual({
      name: 'plate',
      files: [
        { path: 'A01.tif', size: 4 },
        { path: 'meta/plate.xml', size: 2 },
      ],
    });
  });

  it('rejects loose files, several folders and empty selections', () => {
    const fails = (list: File[]) => {
      try {
        folderFromFileList(list);
      } catch (error) {
        return (error as FolderDropError).problem;
      }
      return null;
    };
    expect(fails([new File(['x'], 'a.tif')])).toBe('not_folder');
    expect(fails([picked('a/x.tif', 1), picked('b/y.tif', 1)])).toBe('several');
    expect(fails([])).toBe('empty');
  });
});
