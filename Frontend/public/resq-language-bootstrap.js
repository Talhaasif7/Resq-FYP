try {
  if (localStorage.getItem("resq_language") === "ur") {
    document.documentElement.lang = "ur";
    document.documentElement.dir = "rtl";
  }
} catch {
  // Browsers with blocked storage keep the English/LTR document defaults.
}
