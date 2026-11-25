// Shared ownership prevents a manual voice panel's cleanup from canceling a
// newer automatic critical alert.
let owner: symbol | undefined;
export function speakFor(next: symbol, speech: SpeechSynthesisUtterance) {
  window.speechSynthesis.cancel();
  owner = next;
  window.speechSynthesis.speak(speech);
}
export function cancelSpeechFor(current: symbol) {
  if (owner === current && "speechSynthesis" in window) {
    window.speechSynthesis.cancel();
    owner = undefined;
  }
}
