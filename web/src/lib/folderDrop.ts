/**
 * The listing of a folder dropped from the operating system or chosen with a
 * directory picker (task_0013, control C15). Browsers expose neither absolute
 * paths nor, without uploading, file contents: only the folder name and the
 * relative names and sizes of its files are collected, and the server finds the
 * data-root folder with that listing. No file is read.
 */

import { LOCATE_MAX_FILES, type DroppedFile, type LocateFolderRequest } from '../api/types';

export type FolderDropProblem = 'not_folder' | 'several' | 'too_many' | 'empty' | 'unreadable';

export class FolderDropError extends Error {
  constructor(readonly problem: FolderDropProblem) {
    super(problem);
  }
}

/** Minimal shapes of the File and Directory Entries API used here (also implemented by test doubles). */
export interface DropEntry {
  readonly isFile: boolean;
  readonly isDirectory: boolean;
  readonly name: string;
}
interface DropFileEntry extends DropEntry {
  file(success: (file: File) => void, failure?: (error: unknown) => void): void;
}
interface DropDirectoryEntry extends DropEntry {
  createReader(): { readEntries(success: (entries: DropEntry[]) => void, failure?: (error: unknown) => void): void };
}

/**
 * The entries of a drop event. Call it synchronously inside the `drop` handler:
 * the browser empties the DataTransfer once the handler returns.
 */
export function droppedEntries(items: DataTransferItemList): DropEntry[] {
  const entries: DropEntry[] = [];
  for (const item of Array.from(items)) {
    if (item.kind !== 'file') continue;
    const entry = item.webkitGetAsEntry() as DropEntry | null;
    if (entry) entries.push(entry);
  }
  return entries;
}

function readBatch(reader: ReturnType<DropDirectoryEntry['createReader']>): Promise<DropEntry[]> {
  return new Promise((resolve, reject) => reader.readEntries(resolve, reject));
}

function fileSize(entry: DropFileEntry): Promise<number> {
  return new Promise((resolve, reject) => entry.file((file) => resolve(file.size), reject));
}

/** Walks one dropped directory; the server compares this listing with the data root. */
export async function folderFromEntries(entries: DropEntry[]): Promise<LocateFolderRequest> {
  if (entries.length > 1) throw new FolderDropError('several');
  const [root] = entries;
  if (!root?.isDirectory) throw new FolderDropError('not_folder');
  const files: DroppedFile[] = [];
  const pending: { entry: DropDirectoryEntry; prefix: string }[] = [{ entry: root as DropDirectoryEntry, prefix: '' }];
  try {
    while (pending.length) {
      const { entry, prefix } = pending.shift()!;
      const reader = entry.createReader();
      // readEntries returns the children in batches until an empty batch.
      for (let batch = await readBatch(reader); batch.length; batch = await readBatch(reader)) {
        for (const child of batch) {
          const path = `${prefix}${child.name}`;
          if (child.isDirectory) {
            pending.push({ entry: child as DropDirectoryEntry, prefix: `${path}/` });
          } else if (child.isFile) {
            if (files.length >= LOCATE_MAX_FILES) throw new FolderDropError('too_many');
            files.push({ path, size: await fileSize(child as DropFileEntry) });
          }
        }
      }
    }
  } catch (error) {
    throw error instanceof FolderDropError ? error : new FolderDropError('unreadable');
  }
  if (!files.length) throw new FolderDropError('empty');
  return { name: root.name, files };
}

/** The listing of an `<input type="file" webkitdirectory>` selection. */
export function folderFromFileList(list: FileList | File[]): LocateFolderRequest {
  const files: DroppedFile[] = [];
  let name: string | null = null;
  for (const file of Array.from(list)) {
    const [top, ...rest] = (file.webkitRelativePath || file.name).split('/');
    if (!rest.length || !top) throw new FolderDropError('not_folder');
    if (name !== null && name !== top) throw new FolderDropError('several');
    name = top;
    if (files.length >= LOCATE_MAX_FILES) throw new FolderDropError('too_many');
    files.push({ path: rest.join('/'), size: file.size });
  }
  if (name === null || !files.length) throw new FolderDropError('empty');
  return { name, files };
}
