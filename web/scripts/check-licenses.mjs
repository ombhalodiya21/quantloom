#!/usr/bin/env node
/**
 * Verify installed npm packages contain zero GPL/AGPL/LGPL licenses.
 * Scans node_modules package.json metadata and exits non-zero on copyleft.
 */
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";

const root = join(process.cwd(), "node_modules");
const COPYLEFT_PATTERN =
  /(?<![A-Za-z])(?:A?L?GPL)|GNU\s+(?:Affero\s+|Lesser\s+)?General\s+Public\s+License/i;

function licenseBlob(pkg) {
  const parts = [];
  if (typeof pkg.license === "string") parts.push(pkg.license);
  if (pkg.license && typeof pkg.license === "object" && pkg.license.type) {
    parts.push(String(pkg.license.type));
  }
  if (Array.isArray(pkg.licenses)) {
    for (const entry of pkg.licenses) {
      if (typeof entry === "string") parts.push(entry);
      else if (entry && entry.type) parts.push(String(entry.type));
    }
  }
  return parts.join(" | ");
}

function collectPackageDirs(nodeModulesDir, out = []) {
  if (!existsSync(nodeModulesDir)) return out;
  for (const entry of readdirSync(nodeModulesDir)) {
    if (entry.startsWith(".")) continue;
    const full = join(nodeModulesDir, entry);
    let isDir = false;
    try {
      isDir = statSync(full).isDirectory();
    } catch {
      continue;
    }
    if (!isDir) continue;

    if (entry.startsWith("@")) {
      for (const scoped of readdirSync(full)) {
        const scopedFull = join(full, scoped);
        try {
          if (statSync(scopedFull).isDirectory()) out.push(scopedFull);
        } catch {
          // ignore unreadable entries
        }
      }
      continue;
    }
    out.push(full);
  }
  return out;
}

const packageDirs = collectPackageDirs(root);
const violations = [];
let scanned = 0;

for (const dir of packageDirs) {
  const pkgPath = join(dir, "package.json");
  if (!existsSync(pkgPath)) continue;
  let pkg;
  try {
    pkg = JSON.parse(readFileSync(pkgPath, "utf8"));
  } catch {
    continue;
  }
  scanned += 1;
  const blob = licenseBlob(pkg);
  if (COPYLEFT_PATTERN.test(blob)) {
    violations.push({ name: pkg.name ?? dir, license: blob });
  }
}

if (violations.length > 0) {
  console.error(`FAIL: found ${violations.length} npm package(s) with GPL/AGPL/LGPL licensing:`);
  for (const item of violations.sort((a, b) => a.name.localeCompare(b.name))) {
    console.error(`  - ${item.name}: ${item.license}`);
  }
  process.exit(1);
}

console.log(`OK: scanned ${scanned} npm packages; zero GPL/AGPL/LGPL licenses found.`);
