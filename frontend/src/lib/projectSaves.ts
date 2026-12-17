/** Serialize project writes, including the final one requested by the desktop window. */
export class ProjectSaves {
  saved = "";
  private pending = Promise.resolve("");

  save(state: object, write: () => Promise<{ saved: string; message: string }>): Promise<string> {
    const text = JSON.stringify(state);
    this.pending = this.pending.then(async () => {
      // Compare after the previous write. An undo can restore the original state while a save is in flight.
      if (text === this.saved) return "";
      try {
        const result = await write();
        if (result.saved) this.saved = text;
        return result.message;
      } catch (error) {
        return error instanceof Error ? error.message : "Could not reach the Amberkit core.";
      }
    });
    return this.pending;
  }
}
