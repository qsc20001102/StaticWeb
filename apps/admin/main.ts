import { createApp } from "vue";
// The default copied URL uses the panel origin. Hand article paths on the
// standard split NAS ports to the public reader before loading the login UI.
function readerTarget() {
  if (!/^\/articles\/[a-z0-9_-]+\/$/.test(location.pathname)) return;
  const target = new URL(location.href);
  if (
    /^app-28080-.+\.ugdocker\.link$/.test(target.hostname) &&
    target.protocol === "https:"
  ) {
    target.hostname = target.hostname.replace(/^app-28080-/, "app-28081-");
  } else if (target.port === "28080" && target.protocol === "http:") {
    target.port = "28081";
  } else return;
  return target.href;
}
const reader = readerTarget();
if (reader) location.replace(reader);
else if (import.meta.env.MODE === "legacy") {
  import("./editor.css");
  import("./Legacy.vue").then(({ default: Legacy }) =>
    createApp(Legacy).mount("#app"),
  );
} else {
  import("./App.vue").then(({ default: App }) => createApp(App).mount("#app"));
}
