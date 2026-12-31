/**
 * Idempotent Android project configurator for AarogyaMitr Capacitor 7 + Google Health Connect.
 * Run after `npx cap add android` (before `npx cap sync android`):
 *   node scripts/configure-android.mjs
 */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const mobileDir = path.resolve(__dirname, "..");
const androidDir = path.join(mobileDir, "android");
const repoIconsDir = path.resolve(mobileDir, "..", "public", "icons");

if (!fs.existsSync(androidDir)) {
  console.error(`Android project not found at ${androidDir}. Run "npx cap add android" first.`);
  process.exit(1);
}

// 1. Patch android/variables.gradle (Health Connect v8.14.1 uses minSdk=26, compileSdk=36, targetSdk=36)
const varsPath = path.join(androidDir, "variables.gradle");
if (fs.existsSync(varsPath)) {
  let vars = fs.readFileSync(varsPath, "utf8");
  vars = vars.replace(/minSdkVersion\s*=\s*\d+/, "minSdkVersion = 26");
  vars = vars.replace(/compileSdkVersion\s*=\s*\d+/, "compileSdkVersion = 36");
  vars = vars.replace(/targetSdkVersion\s*=\s*\d+/, "targetSdkVersion = 36");
  fs.writeFileSync(varsPath, vars, "utf8");
  console.log("[configure-android] Updated variables.gradle (minSdk=26, compileSdk=36, targetSdk=36)");
}

// 1b. Bump android/app/build.gradle versionCode/versionName so updates install cleanly over v1.0.0
const appGradlePath = path.join(androidDir, "app", "build.gradle");
if (fs.existsSync(appGradlePath)) {
  let gradle = fs.readFileSync(appGradlePath, "utf8");
  gradle = gradle.replace(/versionCode\s+\d+/, "versionCode 2");
  gradle = gradle.replace(/versionName\s+"[^"]*"/, 'versionName "1.1.0"');
  fs.writeFileSync(appGradlePath, gradle, "utf8");
  console.log("[configure-android] Updated app/build.gradle (versionCode=2, versionName=1.1.0)");
}

// 2. Copy real AarogyaMitr launcher icons into mipmap-* folders
const resDir = path.join(androidDir, "app", "src", "main", "res");
const icon512 = path.join(repoIconsDir, "icon-512.png");
const icon192 = path.join(repoIconsDir, "icon-192.png");
if (fs.existsSync(resDir) && fs.existsSync(icon512) && fs.existsSync(icon192)) {
  const densities = [
    { dir: "mipmap-mdpi", src: icon192 },
    { dir: "mipmap-hdpi", src: icon192 },
    { dir: "mipmap-xhdpi", src: icon192 },
    { dir: "mipmap-xxhdpi", src: icon512 },
    { dir: "mipmap-xxxhdpi", src: icon512 },
  ];
  for (const { dir, src } of densities) {
    const outDir = path.join(resDir, dir);
    fs.mkdirSync(outDir, { recursive: true });
    for (const targetName of ["ic_launcher.png", "ic_launcher_round.png", "ic_launcher_foreground.png"]) {
      fs.copyFileSync(src, path.join(outDir, targetName));
    }
  }
  // Remove Capacitor's default vector foreground so the PNG icon renders cleanly
  const defaultFg = path.join(resDir, "drawable", "ic_launcher_foreground.xml");
  const defaultBg = path.join(resDir, "drawable-v24", "ic_launcher_foreground.xml");
  for (const p of [defaultFg, defaultBg]) {
    if (fs.existsSync(p)) {
      fs.unlinkSync(p);
    }
  }
  console.log("[configure-android] Copied AarogyaMitr launcher icons into mipmap-* directories");
}

// 3. Patch AndroidManifest.xml with read-only Health Connect permissions, queries & tools:node="remove" for WRITE_*
const manifestPath = path.join(androidDir, "app", "src", "main", "AndroidManifest.xml");
if (fs.existsSync(manifestPath)) {
  let manifest = fs.readFileSync(manifestPath, "utf8");

  if (!manifest.includes("xmlns:tools=")) {
    manifest = manifest.replace(
      "<manifest ",
      '<manifest xmlns:tools="http://schemas.android.com/tools" '
    );
  }

  const readPermissions = [
    "android.permission.health.READ_HEART_RATE",
    "android.permission.health.READ_RESTING_HEART_RATE",
    "android.permission.health.READ_HEART_RATE_VARIABILITY",
    "android.permission.health.READ_OXYGEN_SATURATION",
    "android.permission.health.READ_RESPIRATORY_RATE",
    "android.permission.health.READ_SLEEP",
    "android.permission.health.READ_STEPS",
    "android.permission.health.READ_BLOOD_PRESSURE",
    "android.permission.health.READ_BLOOD_GLUCOSE",
    "android.permission.health.READ_EXERCISE",
    "android.permission.health.READ_ACTIVE_CALORIES_BURNED",
    "android.permission.SCHEDULE_EXACT_ALARM",
    "android.permission.POST_NOTIFICATIONS",
    "android.permission.CAMERA",
    "android.permission.RECORD_AUDIO",
  ];

  // Strip unused WRITE_* Health Connect permissions injected by the plugin manifest
  const writePermsToRemove = [
    "android.permission.health.WRITE_STEPS",
    "android.permission.health.WRITE_DISTANCE",
    "android.permission.health.WRITE_ACTIVE_CALORIES_BURNED",
    "android.permission.health.WRITE_HEART_RATE",
    "android.permission.health.WRITE_WEIGHT",
    "android.permission.health.WRITE_SLEEP",
    "android.permission.health.WRITE_RESPIRATORY_RATE",
    "android.permission.health.WRITE_OXYGEN_SATURATION",
    "android.permission.health.WRITE_RESTING_HEART_RATE",
    "android.permission.health.WRITE_HEART_RATE_VARIABILITY",
    "android.permission.health.WRITE_VO2_MAX",
    "android.permission.health.WRITE_BLOOD_PRESSURE",
    "android.permission.health.WRITE_BLOOD_GLUCOSE",
    "android.permission.health.WRITE_BODY_TEMPERATURE",
    "android.permission.health.WRITE_HEIGHT",
    "android.permission.health.WRITE_FLOORS_CLIMBED",
    "android.permission.health.WRITE_BODY_FAT",
    "android.permission.health.WRITE_BASAL_BODY_TEMPERATURE",
    "android.permission.health.WRITE_BASAL_METABOLIC_RATE",
    "android.permission.health.WRITE_TOTAL_CALORIES_BURNED",
    "android.permission.health.WRITE_MINDFULNESS",
    "android.permission.health.WRITE_HYDRATION",
    "android.permission.health.WRITE_NUTRITION",
  ];

  const linesToInject = [];
  for (const perm of readPermissions) {
    if (!manifest.includes(`android:name="${perm}"`)) {
      linesToInject.push(`    <uses-permission android:name="${perm}" />`);
    }
  }
  for (const perm of writePermsToRemove) {
    if (!manifest.includes(`android:name="${perm}"`)) {
      linesToInject.push(`    <uses-permission android:name="${perm}" tools:node="remove" />`);
    }
  }

  if (!manifest.includes("com.google.android.apps.healthdata")) {
    linesToInject.push(
      `    <queries>\n        <package android:name="com.google.android.apps.healthdata" />\n    </queries>`
    );
  }

  if (linesToInject.length > 0) {
    manifest = manifest.replace(
      "</manifest>",
      `${linesToInject.join("\n")}\n</manifest>`
    );
  }

  // Enforce HTTPS-only WebView traffic
  if (!manifest.includes("android:usesCleartextTraffic=")) {
    manifest = manifest.replace(
      "<application",
      '<application\n        android:usesCleartextTraffic="false"'
    );
  } else {
    manifest = manifest.replace(
      /android:usesCleartextTraffic="true"/,
      'android:usesCleartextTraffic="false"'
    );
  }

  fs.writeFileSync(manifestPath, manifest, "utf8");
  console.log("[configure-android] Patched AndroidManifest.xml (read-only Health Connect + Health Connect query + HTTPS-only)");
}

// 4. Patch strings.xml so app name is guaranteed AarogyaMitr
const stringsPath = path.join(resDir, "values", "strings.xml");
if (fs.existsSync(stringsPath)) {
  let xml = fs.readFileSync(stringsPath, "utf8");
  xml = xml.replace(
    /<string name="app_name">[^<]*<\/string>/,
    '<string name="app_name">AarogyaMitr</string>'
  );
  xml = xml.replace(
    /<string name="title_activity_main">[^<]*<\/string>/,
    '<string name="title_activity_main">AarogyaMitr</string>'
  );
  fs.writeFileSync(stringsPath, xml, "utf8");
  console.log("[configure-android] Verified strings.xml app_name=AarogyaMitr");
}

console.log("[configure-android] Done.");
