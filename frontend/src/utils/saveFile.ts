import { save } from '@tauri-apps/plugin-dialog';
import { writeFile } from '@tauri-apps/plugin-fs';

/**
 * Save bytes to a file the user chooses. In the desktop app this opens a
 * "Save as" dialog; in a plain browser (dev) it downloads the file.
 * Returns the saved path/name, or null if the user cancelled.
 */
export async function saveBytes(
  bytes: Uint8Array, fileName: string, extension: string, typeLabel: string,
): Promise<string | null> {
  if ('__TAURI_INTERNALS__' in window) {
    const path = await save({
      title: 'Save as',
      defaultPath: fileName,
      filters: [{ name: typeLabel, extensions: [extension] }],
    });
    if (!path) return null;
    await writeFile(path, bytes);
    return path;
  }
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([bytes.slice()]));
  link.download = fileName;
  link.click();
  URL.revokeObjectURL(link.href);
  return fileName;
}
