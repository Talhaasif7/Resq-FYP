import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { LanguageProvider } from "@/contexts/LanguageContext";
import VoiceMemoRecorder from "@/components/organisms/VoiceMemoRecorder";

class FakeRecorder {
  static isTypeSupported(type: string) {
    return type === "audio/webm;codecs=opus";
  }
  state: RecordingState = "inactive";
  mimeType = "audio/webm;codecs=opus";
  ondataavailable: ((event: BlobEvent) => void) | null = null;
  onstop: (() => void) | null = null;
  onerror: (() => void) | null = null;
  start() {
    this.state = "recording";
  }
  stop() {
    this.state = "inactive";
    this.ondataavailable?.({
      data: new Blob([new Uint8Array([0x1a, 0x45, 0xdf, 0xa3, 1])], {
        type: "audio/webm",
      }),
    } as BlobEvent);
    this.onstop?.();
  }
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("bilingual voice evidence", () => {
  it.each(["en", "ur"] as const)("records and labels a %s voice note", async (language) => {
    const stopTrack = vi.fn();
    const stream = { getTracks: () => [{ stop: stopTrack }] } as unknown as MediaStream;
    vi.stubGlobal("MediaRecorder", FakeRecorder);
    Object.defineProperty(navigator, "mediaDevices", {
      configurable: true,
      value: { getUserMedia: vi.fn().mockResolvedValue(stream) },
    });
    vi.stubGlobal("URL", {
      ...URL,
      createObjectURL: vi.fn().mockReturnValue("blob:voice-preview"),
      revokeObjectURL: vi.fn(),
    });
    const onChange = vi.fn();
    const onRecordingChange = vi.fn();
    render(
      <LanguageProvider>
        <VoiceMemoRecorder
          language={language}
          disabled={false}
          onChange={onChange}
          onRecordingChange={onRecordingChange}
        />
      </LanguageProvider>,
    );
    fireEvent.click(screen.getByRole("button", { name: /record voice note/i }));
    await waitFor(() =>
      expect(screen.getByRole("button", { name: /stop recording/i })).toBeVisible(),
    );
    fireEvent.click(screen.getByRole("button", { name: /stop recording/i }));
    await waitFor(() => expect(onChange).toHaveBeenCalledOnce());
    const file = onChange.mock.calls[0]?.[0] as File;
    expect(file.name).toBe(`resq-${language}-voice.webm`);
    expect(file.type).toBe("audio/webm");
    expect(stopTrack).toHaveBeenCalled();
    expect(onRecordingChange).toHaveBeenNthCalledWith(1, true);
    expect(onRecordingChange).toHaveBeenLastCalledWith(false);
  });
});
