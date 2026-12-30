// The same as harness/labels.py is_other_language and NOT_READ. The Gym says it in its notes; the
// record of a plain question does not, so the page has to.
export const NOT_READ = "This answer is not in English. Finbuzz checked where its figures come from, but it can check only in English whether a figure stands beside the right name. Compare the names yourself.";
const INDIAN = /[\u0600-\u06ff\u0900-\u0dff]/;
const HINDI = new Set((
  "hai hain hoga hogi honge hota hoti hote aap aapko aapka aapki aapke mujhe mera meri mere apna "
  + "apni apne ka ki ke ko se mein kya kitna kitni kitne nahi nahin aur yeh woh lekin agar sirf "
  + "bhi dena denge lagega lagta lagti karna karke raha rahe rahi milega milenge gaya gayi rupaye"
).split(" "));

export const isOtherLanguage = (text: string): boolean =>
  INDIAN.test(text) || new Set((text.toLowerCase().match(/[a-z]+/g) ?? []).filter((w) => HINDI.has(w))).size >= 2;
