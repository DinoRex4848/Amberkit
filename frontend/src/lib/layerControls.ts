import type { Layer, LayerSetting } from "./types";

/** Keep visibility rules attached to the same choice in the script editor. */
export function renameSetting(settings: LayerSetting[], index: number, id: string) {
  const old = settings[index].id;
  return settings.map((setting, i) => {
    if (i === index) return { ...setting, id };
    if (!setting.show_if || !Object.hasOwn(setting.show_if, old)) return setting;
    const { [old]: value, ...rest } = setting.show_if;
    return { ...setting, show_if: { ...rest, [id]: value } };
  });
}

/** Hidden settings keep their values when a layer switches modes. */
export function layerControls(layer: Pick<Layer, "settings" | "help">) {
  const settings = layer.settings.filter((setting) =>
    !setting.show_if || Object.entries(setting.show_if).every(([id, value]) =>
      layer.settings.some((other) => other.id === id && other.value === value),
    ),
  );
  for (const setting of settings) {
    const help = setting.options?.find((option) => option.value === setting.value)?.help;
    if (help) return { settings, help };
  }
  return { settings, help: layer.help };
}
