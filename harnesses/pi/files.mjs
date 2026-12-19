import { constants, closeSync, fstatSync, lstatSync, openSync, readFileSync, realpathSync } from "node:fs";
import { createHash } from "node:crypto";
import { isAbsolute, join, normalize, relative, sep } from "node:path";

export const sha256 = (data) => createHash("sha256").update(data).digest("hex");
export const samePath = (a, b) => process.platform === "win32"
  ? normalize(a).toLowerCase() === normalize(b).toLowerCase() : normalize(a) === normalize(b);

export function relativeFile(value) {
  if (typeof value !== "string" || value.length > 240 || value.split("/").some((part) =>
    !part || /[\\:<>"|?*\x00-\x1f]/u.test(part) || /[. ]$/u.test(part)
    || /^(?:con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])(?:\.|$)/iu.test(part))) {
    throw new Error("Expected a canonical relative filename");
  }
  return value;
}

export function inside(root, target) {
  const suffix = relative(root, target);
  return suffix !== "" && suffix !== ".." && !suffix.startsWith(".." + sep) && !isAbsolute(suffix);
}

export function plainDirectory(path) {
  if (!isAbsolute(path) || !samePath(path, realpathSync(path)) || !lstatSync(path).isDirectory()) {
    throw new Error("Expected an absolute canonical directory");
  }
  return realpathSync(path);
}

export function plainFile(path, allowHardlink = false) {
  const stat = lstatSync(path);
  if (!isAbsolute(path) || !stat.isFile() || !allowHardlink && stat.nlink !== 1 || !samePath(path, realpathSync(path))) {
    throw new Error("Expected a canonical unlinked file");
  }
  return stat;
}

export function scopedFile(root, name) {
  const parts = relativeFile(name).split("/");
  let parent = plainDirectory(root);
  for (const part of parts.slice(0, -1)) parent = plainDirectory(join(parent, part));
  const file = join(parent, parts.at(-1));
  if (!inside(root, file)) throw new Error("File outside scope");
  plainFile(file);
  return file;
}

// Read through the checked descriptor and reject unlink/replace races before use.
export function withCheckedFile(file, flags, limit, callback, allowHardlink = false) {
  const before = plainFile(file, allowHardlink);
  if (before.size > limit) throw new Error("File exceeds limit");
  const fd = openSync(file, flags | (constants.O_NOFOLLOW ?? 0));
  try {
    const opened = fstatSync(fd);
    if (!opened.isFile() || opened.nlink !== before.nlink || opened.ino !== before.ino
        || opened.dev !== before.dev || opened.size > limit) throw new Error("File changed");
    return callback(fd);
  } finally {
    closeSync(fd);
  }
}

export function readChecked(file, limit, digest) {
  const bytes = withCheckedFile(file, constants.O_RDONLY, limit, (fd) => readFileSync(fd));
  if (bytes.length > limit || (digest && sha256(bytes) !== digest)) throw new Error("File integrity mismatch");
  return bytes;
}

// Managed Python installs can hardlink their interpreter to the package cache.
// This exception applies only to a preapproved executable pinned by content.
export function checkPinnedExecutable(file, limit, digest) {
  const bytes = withCheckedFile(file, constants.O_RDONLY, limit, (fd) => readFileSync(fd), true);
  if (bytes.length > limit || !digest || sha256(bytes) !== digest) throw new Error("Executable integrity mismatch");
}

export function inputName(name) {
  const canonical = relativeFile(name);
  if (canonical.toLowerCase().split("/").some((part) =>
      part === "report.md" || part === ".pi" || part === ".opencode" || part === ".git"
      || part === "agents.md" || part === "claude.md" || part === "system.md" || part === "append_system.md")) {
    throw new Error("Reserved or prior-report input");
  }
  return canonical;
}
