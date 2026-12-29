import { connect } from "../apps/admin/channel";

import { validateDocument } from "../packages/renderer/validate";
const frame = document.querySelector("iframe")!;
const channel = connect(
  frame,
  () => {},
  async () => {
    const image = await (await fetch("/photo.png")).arrayBuffer();
    channel.update(
      validateDocument(await (await fetch("/input.json")).json()),
      "/",
      { asset_portrait: image },
      null,
    );
  },
);
