// Whether an error Vue hands to a boundary came from an event handler (S2538). Vue says so in words while developing, and
// by a number in a shipped build, as the end of an address; a test takes the number from Vue's own shipped build.
export const ofAPress = (info: string): boolean => /event handler$|#runtime-[56]$/.test(info)
