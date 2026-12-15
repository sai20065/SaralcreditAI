/* Owner account: phone login, profile, photos, the account's own loan file and the Account Aggregator sandbox.
   Loads after app.js and reuses its helpers ($, esc, api, post, toast, openDlg, closeDlg, lang, setLang, setRoute, icons, money). */
(function () {
  'use strict';
  const T = {
    en: {
      login: 'Log in', account: 'My account', loginH: 'Your business account', loginP: 'Enter your mobile number. No OTP for now, so anyone who knows the number can open this account. Do not put real documents here yet.',
      phone: 'Mobile number', yourName: 'Your name', enter: 'Continue', guest: 'Look around with sample data', profileH: 'Business profile', profileP: 'Banks see the name, area, photo and amount when you list your file. They see the rest only after unlocking.',
      biz: 'Business name', sector: 'Type of business', district: 'District', area: 'Area', pin: 'PIN code', udyam: 'Udyam number', gstin: 'GSTIN', pan: 'PAN', amount: 'Loan amount needed (Rs)', purpose: 'What is the loan for?',
      photo: 'Photo of your business', logo: 'Logo (optional)', take: 'Take photo', upload: 'Upload', save: 'Save', close: 'Close', logout: 'Log out', saved: 'Saved', choose: 'Choose',
      fileH: 'Your loan file', fileP: 'Built only from your profile and your books. Nothing is typed in for you.', indicative: 'Indicative, not sealed', edit: 'Edit profile', check: 'What is in your file', figures: 'Figures', nofig: 'No books yet. Send a bill in Chat to start.',
      sources: 'Sources', seal: 'Why it cannot be sealed yet', listH: 'Show my file to banks', listC: 'I agree that lenders on this marketplace can see my business name, area, photo and loan amount, and after unlocking my figures, Udyam, GSTIN and PAN. I can switch this off.', listed: 'Your file is listed.', unlisted: 'Your file is not listed.',
      qH: 'Questions from lenders', noq: 'No questions yet.', answer: 'Send answer', accH: 'Who opened your file', noacc: 'Nobody has opened it yet.',
      aaH: 'Bank statement through an Account Aggregator', aaP: 'Sandbox only. No bank is contacted and the transactions are made up, so they are not added to your books or your file.', aaAsk: 'Try the consent flow', aaOk: 'Approve', aaNo: 'Reject', aaStop: 'Withdraw', sim: 'SIMULATED', months: 'months', perMonth: 'a month in', txns: 'transactions',
      st_requested: 'Waiting for your approval', st_approved: 'Approved', st_rejected: 'Rejected', st_revoked: 'Withdrawn',
      nextH: 'What to do next', nextP: 'steps done. Points show how much each step matters here; they are not a credit score.', pts: 'points', nothing: 'Nothing left on the list.', docH: 'Documents your bank may ask for', docP: 'I ask one question at a time. Say "I do not have it" any time and I will skip it for good.', docHave: 'Yes, I have it', docNo: 'I do not have it', docLater: 'Later', docStop: 'Stop asking for a week', docList: 'Your full list', docBanks: 'banks list it', docMake: 'We can prepare this for you', docNote: 'Banks differ, so confirm the exact list with your bank.', ds_on_file: 'On file', ds_have: 'You have it', ds_not_have: 'Skipped', ds_later: 'Later', ds_open: 'Not asked yet', ds_guided: 'Bank will guide you',
      wiH: 'What if I borrow a different amount?', wiGo: 'Check', wiAmt: 'Amount (Rs)', wiPer: 'months', wiEmi: 'monthly payment', wiMax: 'largest comfortable loan', wiMeets: 'enough cash', wiBelow: 'not enough cash',
      memH: 'What we remember about you', forget: 'Forget',
    },
    hi: {
      login: 'लॉग इन', account: 'मेरा खाता', loginH: 'आपके कारोबार का खाता', loginP: 'अपना मोबाइल नंबर डालें। अभी OTP नहीं है, इसलिए नंबर जानने वाला कोई भी यह खाता खोल सकता है। अभी असली दस्तावेज़ न डालें।',
      phone: 'मोबाइल नंबर', yourName: 'आपका नाम', enter: 'आगे बढ़ें', guest: 'नमूना डेटा के साथ देखें', profileH: 'कारोबार प्रोफ़ाइल', profileP: 'फ़ाइल दिखाने पर बैंक नाम, इलाका, फ़ोटो और रकम देखते हैं। बाकी अनलॉक के बाद ही।',
      biz: 'कारोबार का नाम', sector: 'कारोबार का प्रकार', district: 'ज़िला', area: 'इलाका', pin: 'पिन कोड', udyam: 'उद्यम नंबर', gstin: 'GSTIN', pan: 'PAN', amount: 'कितना ऋण चाहिए (₹)', purpose: 'ऋण किस काम के लिए?',
      photo: 'कारोबार की फ़ोटो', logo: 'लोगो (वैकल्पिक)', take: 'फ़ोटो लें', upload: 'अपलोड', save: 'सहेजें', close: 'बंद करें', logout: 'लॉग आउट', saved: 'सहेज लिया', choose: 'चुनें',
      fileH: 'आपकी ऋण फ़ाइल', fileP: 'केवल आपकी प्रोफ़ाइल और बही से बनी है।', indicative: 'संकेतात्मक, सील नहीं', edit: 'प्रोफ़ाइल बदलें', check: 'आपकी फ़ाइल में क्या है', figures: 'आँकड़े', nofig: 'अभी बही खाली है। शुरू करने के लिए चैट में बिल भेजें।',
      sources: 'स्रोत', seal: 'अभी सील क्यों नहीं हो सकती', listH: 'मेरी फ़ाइल बैंकों को दिखाएँ', listC: 'मैं सहमत हूँ कि इस बाज़ार के ऋणदाता मेरे कारोबार का नाम, इलाका, फ़ोटो और ऋण राशि देख सकते हैं, और अनलॉक के बाद मेरे आँकड़े, उद्यम, GSTIN और PAN। मैं इसे बंद कर सकता/सकती हूँ।', listed: 'आपकी फ़ाइल सूची में है।', unlisted: 'आपकी फ़ाइल सूची में नहीं है।',
      qH: 'ऋणदाताओं के सवाल', noq: 'अभी कोई सवाल नहीं।', answer: 'जवाब भेजें', accH: 'आपकी फ़ाइल किसने खोली', noacc: 'अभी किसी ने नहीं खोली।',
      aaH: 'अकाउंट एग्रीगेटर से बैंक स्टेटमेंट', aaP: 'केवल सैंडबॉक्स। किसी बैंक से संपर्क नहीं होता और लेन-देन बनावटी हैं, इसलिए वे आपकी बही या फ़ाइल में नहीं जुड़ते।', aaAsk: 'सहमति प्रक्रिया आज़माएँ', aaOk: 'मंज़ूर', aaNo: 'नामंज़ूर', aaStop: 'वापस लें', sim: 'बनावटी', months: 'महीने', perMonth: 'हर महीने आमद', txns: 'लेन-देन',
      st_requested: 'आपकी मंज़ूरी का इंतज़ार', st_approved: 'मंज़ूर', st_rejected: 'नामंज़ूर', st_revoked: 'वापस लिया',
      nextH: 'आगे क्या करें', nextP: 'कदम पूरे। अंक बताते हैं कि हर कदम यहाँ कितना ज़रूरी है; ये क्रेडिट स्कोर नहीं हैं।', pts: 'अंक', nothing: 'सूची में कुछ बाकी नहीं।', docH: 'आपका बैंक कौन से काग़ज़ माँग सकता है', docP: 'मैं एक बार में एक ही सवाल पूछता हूँ। कभी भी "मेरे पास नहीं है" कहें, मैं उसे हमेशा के लिए छोड़ दूँगा।', docHave: 'हाँ, मेरे पास है', docNo: 'मेरे पास नहीं है', docLater: 'बाद में', docStop: 'एक हफ़्ते तक न पूछें', docList: 'आपकी पूरी सूची', docBanks: 'बैंक माँगते हैं', docMake: 'यह हम आपके लिए बना सकते हैं', docNote: 'बैंक अलग-अलग होते हैं, इसलिए सटीक सूची अपने बैंक से पूछ लें।', ds_on_file: 'फ़ाइल में है', ds_have: 'आपके पास है', ds_not_have: 'छोड़ा गया', ds_later: 'बाद में', ds_open: 'अभी पूछा नहीं', ds_guided: 'बैंक बताएगा',
      wiH: 'अलग रकम लूँ तो?', wiGo: 'जाँचें', wiAmt: 'रकम (₹)', wiPer: 'महीने', wiEmi: 'मासिक किस्त', wiMax: 'आराम से चुकाने लायक सबसे बड़ा ऋण', wiMeets: 'नकदी काफ़ी', wiBelow: 'नकदी कम',
      memH: 'हमें आपके बारे में क्या याद है', forget: 'भूल जाएँ',
    },
    kn: {
      login: 'ಲಾಗಿನ್', account: 'ನನ್ನ ಖಾತೆ', loginH: 'ನಿಮ್ಮ ವ್ಯಾಪಾರ ಖಾತೆ', loginP: 'ನಿಮ್ಮ ಮೊಬೈಲ್ ಸಂಖ್ಯೆ ನಮೂದಿಸಿ. ಸದ್ಯ OTP ಇಲ್ಲ, ಆದ್ದರಿಂದ ಸಂಖ್ಯೆ ತಿಳಿದ ಯಾರಾದರೂ ಈ ಖಾತೆ ತೆರೆಯಬಹುದು. ಇನ್ನೂ ನಿಜವಾದ ದಾಖಲೆ ಹಾಕಬೇಡಿ.',
      phone: 'ಮೊಬೈಲ್ ಸಂಖ್ಯೆ', yourName: 'ನಿಮ್ಮ ಹೆಸರು', enter: 'ಮುಂದುವರಿಸಿ', guest: 'ಮಾದರಿ ಮಾಹಿತಿಯೊಂದಿಗೆ ನೋಡಿ', profileH: 'ವ್ಯಾಪಾರ ಪ್ರೊಫೈಲ್', profileP: 'ನೀವು ಫೈಲ್ ಪಟ್ಟಿ ಮಾಡಿದಾಗ ಬ್ಯಾಂಕ್ ಹೆಸರು, ಪ್ರದೇಶ, ಫೋಟೋ ಮತ್ತು ಮೊತ್ತ ನೋಡುತ್ತದೆ. ಉಳಿದದ್ದು ಅನ್‌ಲಾಕ್ ನಂತರ ಮಾತ್ರ.',
      biz: 'ವ್ಯಾಪಾರದ ಹೆಸರು', sector: 'ವ್ಯಾಪಾರದ ಬಗೆ', district: 'ಜಿಲ್ಲೆ', area: 'ಪ್ರದೇಶ', pin: 'ಪಿನ್ ಕೋಡ್', udyam: 'ಉದ್ಯಮ ಸಂಖ್ಯೆ', gstin: 'GSTIN', pan: 'PAN', amount: 'ಬೇಕಾದ ಸಾಲ (₹)', purpose: 'ಸಾಲ ಯಾವುದಕ್ಕೆ?',
      photo: 'ನಿಮ್ಮ ವ್ಯಾಪಾರದ ಫೋಟೋ', logo: 'ಲೋಗೋ (ಐಚ್ಛಿಕ)', take: 'ಫೋಟೋ ತೆಗೆಯಿರಿ', upload: 'ಅಪ್‌ಲೋಡ್', save: 'ಉಳಿಸಿ', close: 'ಮುಚ್ಚಿ', logout: 'ಲಾಗ್ ಔಟ್', saved: 'ಉಳಿಸಲಾಗಿದೆ', choose: 'ಆರಿಸಿ',
      fileH: 'ನಿಮ್ಮ ಸಾಲ ಫೈಲ್', fileP: 'ನಿಮ್ಮ ಪ್ರೊಫೈಲ್ ಮತ್ತು ಲೆಕ್ಕದಿಂದ ಮಾತ್ರ ರಚಿಸಲಾಗಿದೆ.', indicative: 'ಸೂಚಕ, ಸೀಲ್ ಆಗಿಲ್ಲ', edit: 'ಪ್ರೊಫೈಲ್ ಬದಲಿಸಿ', check: 'ನಿಮ್ಮ ಫೈಲ್‌ನಲ್ಲಿ ಏನಿದೆ', figures: 'ಅಂಕಿಗಳು', nofig: 'ಇನ್ನೂ ಲೆಕ್ಕ ಇಲ್ಲ. ಪ್ರಾರಂಭಿಸಲು ಚಾಟ್‌ನಲ್ಲಿ ಬಿಲ್ ಕಳುಹಿಸಿ.',
      sources: 'ಮೂಲಗಳು', seal: 'ಇನ್ನೂ ಸೀಲ್ ಆಗದಿರುವ ಕಾರಣ', listH: 'ನನ್ನ ಫೈಲ್ ಬ್ಯಾಂಕ್‌ಗಳಿಗೆ ತೋರಿಸಿ', listC: 'ಈ ಮಾರುಕಟ್ಟೆಯ ಸಾಲದಾತರು ನನ್ನ ವ್ಯಾಪಾರದ ಹೆಸರು, ಪ್ರದೇಶ, ಫೋಟೋ ಮತ್ತು ಸಾಲ ಮೊತ್ತ ನೋಡಬಹುದು, ಅನ್‌ಲಾಕ್ ನಂತರ ಅಂಕಿಗಳು, ಉದ್ಯಮ, GSTIN ಮತ್ತು PAN ನೋಡಬಹುದು ಎಂದು ಒಪ್ಪುತ್ತೇನೆ. ಇದನ್ನು ನಿಲ್ಲಿಸಬಹುದು.', listed: 'ನಿಮ್ಮ ಫೈಲ್ ಪಟ್ಟಿಯಲ್ಲಿದೆ.', unlisted: 'ನಿಮ್ಮ ಫೈಲ್ ಪಟ್ಟಿಯಲ್ಲಿಲ್ಲ.',
      qH: 'ಸಾಲದಾತರ ಪ್ರಶ್ನೆಗಳು', noq: 'ಇನ್ನೂ ಪ್ರಶ್ನೆಗಳಿಲ್ಲ.', answer: 'ಉತ್ತರ ಕಳುಹಿಸಿ', accH: 'ನಿಮ್ಮ ಫೈಲ್ ಯಾರು ತೆರೆದರು', noacc: 'ಇನ್ನೂ ಯಾರೂ ತೆರೆದಿಲ್ಲ.',
      aaH: 'ಅಕೌಂಟ್ ಅಗ್ರಿಗೇಟರ್ ಮೂಲಕ ಬ್ಯಾಂಕ್ ವಿವರ', aaP: 'ಸ್ಯಾಂಡ್‌ಬಾಕ್ಸ್ ಮಾತ್ರ. ಯಾವ ಬ್ಯಾಂಕನ್ನೂ ಸಂಪರ್ಕಿಸುವುದಿಲ್ಲ, ವಹಿವಾಟುಗಳು ಕಲ್ಪಿತ, ಆದ್ದರಿಂದ ಅವು ನಿಮ್ಮ ಲೆಕ್ಕ ಅಥವಾ ಫೈಲ್‌ಗೆ ಸೇರುವುದಿಲ್ಲ.', aaAsk: 'ಸಮ್ಮತಿ ಪ್ರಕ್ರಿಯೆ ಪ್ರಯತ್ನಿಸಿ', aaOk: 'ಒಪ್ಪಿಗೆ', aaNo: 'ತಿರಸ್ಕರಿಸಿ', aaStop: 'ಹಿಂಪಡೆಯಿರಿ', sim: 'ಕಲ್ಪಿತ', months: 'ತಿಂಗಳು', perMonth: 'ತಿಂಗಳಿಗೆ ಒಳಹರಿವು', txns: 'ವಹಿವಾಟುಗಳು',
      st_requested: 'ನಿಮ್ಮ ಒಪ್ಪಿಗೆಗೆ ಕಾಯುತ್ತಿದೆ', st_approved: 'ಒಪ್ಪಿಗೆ ಆಗಿದೆ', st_rejected: 'ತಿರಸ್ಕೃತ', st_revoked: 'ಹಿಂಪಡೆಯಲಾಗಿದೆ',
      nextH: 'ಮುಂದೆ ಏನು ಮಾಡಬೇಕು', nextP: 'ಹಂತಗಳು ಮುಗಿದಿವೆ. ಅಂಕಗಳು ಪ್ರತಿ ಹಂತ ಇಲ್ಲಿ ಎಷ್ಟು ಮುಖ್ಯ ಎಂದು ತೋರಿಸುತ್ತವೆ; ಇವು ಕ್ರೆಡಿಟ್ ಸ್ಕೋರ್ ಅಲ್ಲ.', pts: 'ಅಂಕ', nothing: 'ಪಟ್ಟಿಯಲ್ಲಿ ಏನೂ ಉಳಿದಿಲ್ಲ.', docH: 'ನಿಮ್ಮ ಬ್ಯಾಂಕ್ ಕೇಳಬಹುದಾದ ದಾಖಲೆಗಳು', docP: 'ನಾನು ಒಮ್ಮೆಗೆ ಒಂದೇ ಪ್ರಶ್ನೆ ಕೇಳುತ್ತೇನೆ. ಯಾವಾಗ ಬೇಕಾದರೂ "ನನ್ನ ಬಳಿ ಇಲ್ಲ" ಎಂದರೆ ಅದನ್ನು ಶಾಶ್ವತವಾಗಿ ಬಿಟ್ಟುಬಿಡುತ್ತೇನೆ.', docHave: 'ಹೌದು, ಇದೆ', docNo: 'ನನ್ನ ಬಳಿ ಇಲ್ಲ', docLater: 'ನಂತರ', docStop: 'ಒಂದು ವಾರ ಕೇಳಬೇಡಿ', docList: 'ನಿಮ್ಮ ಪೂರ್ಣ ಪಟ್ಟಿ', docBanks: 'ಬ್ಯಾಂಕ್‌ಗಳು ಕೇಳುತ್ತವೆ', docMake: 'ಇದನ್ನು ನಾವು ನಿಮಗಾಗಿ ತಯಾರಿಸಬಹುದು', docNote: 'ಬ್ಯಾಂಕ್‌ಗಳು ಬೇರೆ ಬೇರೆ; ನಿಖರ ಪಟ್ಟಿಯನ್ನು ನಿಮ್ಮ ಬ್ಯಾಂಕ್‌ನಲ್ಲಿ ಕೇಳಿ.', ds_on_file: 'ಫೈಲ್‌ನಲ್ಲಿದೆ', ds_have: 'ನಿಮ್ಮ ಬಳಿ ಇದೆ', ds_not_have: 'ಬಿಡಲಾಗಿದೆ', ds_later: 'ನಂತರ', ds_open: 'ಇನ್ನೂ ಕೇಳಿಲ್ಲ', ds_guided: 'ಬ್ಯಾಂಕ್ ತಿಳಿಸುತ್ತದೆ',
      wiH: 'ಬೇರೆ ಮೊತ್ತ ಸಾಲ ಪಡೆದರೆ?', wiGo: 'ಪರೀಕ್ಷಿಸಿ', wiAmt: 'ಮೊತ್ತ (₹)', wiPer: 'ತಿಂಗಳು', wiEmi: 'ತಿಂಗಳ ಕಂತು', wiMax: 'ಸುಲಭವಾಗಿ ತೀರಿಸಬಹುದಾದ ಗರಿಷ್ಠ ಸಾಲ', wiMeets: 'ನಗದು ಸಾಕು', wiBelow: 'ನಗದು ಸಾಲದು',
      memH: 'ನಿಮ್ಮ ಬಗ್ಗೆ ನಾವು ನೆನಪಿಟ್ಟಿರುವುದು', forget: 'ಮರೆಯಿರಿ',
    },
  };
  const s = k => (T[lang] || T.en)[k] || T.en[k] || k;
  const SECTORS = [['paper_products', 'Paper products'], ['manufacturing', 'Other manufacturing'], ['garments', 'Tailoring / garments'], ['kirana', 'Kirana / retail'], ['food', 'Food / catering'], ['services', 'Services']];
  const DISTRICTS = [['Bengaluru', 'Bengaluru Urban'], ['Mysuru', 'Mysuru'], ['Hubli', 'Hubli-Dharwad'], ['Other', 'Other']];
  let profile = null, allowed = true;

  const node = html => { const d = document.createElement('div'); d.innerHTML = html.trim(); return d.firstChild; };
  const form = async (path, fd) => { const r = await fetch(path, { method: 'POST', body: fd }); const d = await r.json().catch(() => ({})); if (!r.ok) throw new Error(d.detail || 'HTTP ' + r.status); return d; };
  async function send(path, body) {
    const r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : 'HTTP ' + r.status);
    return d;
  }
  const fail = e => toast(e.message || 'Something went wrong', 'err');

  /* ---------- login ---------- */
  function loginDialog() {
    let d = $('acLogin'); if (d) d.remove();
    d = node('<div class="scrim" id="acLogin" role="dialog" aria-modal="true" aria-labelledby="acLoginH"><form class="dlg" novalidate>' +
      '<h2 id="acLoginH">' + esc(s('loginH')) + '</h2><p>' + esc(s('loginP')) + '</p>' +
      '<label for="acPhone">' + esc(s('phone')) + '</label><input id="acPhone" inputmode="tel" autocomplete="tel" maxlength="16" required>' +
      '<label for="acName">' + esc(s('yourName')) + '</label><input id="acName" maxlength="60" autocomplete="name">' +
      '<div class="ac-err" id="acErr" role="alert"></div>' +
      '<div class="row"><button type="button" class="ghost" id="acGuest">' + esc(s('guest')) + '</button><button class="primary">' + esc(s('enter')) + '</button></div></form></div>');
    document.body.appendChild(d);
    d.querySelector('#acGuest').onclick = () => { sessionStorage.setItem('scai_guest', '1'); closeDlg(d); };
    d.querySelector('form').onsubmit = async e => {
      e.preventDefault();
      try {
        await send('/auth/login', { phone: d.querySelector('#acPhone').value, name: d.querySelector('#acName').value });
        localStorage.removeItem('scai_cert'); localStorage.removeItem('scai_owner_listed');
        location.reload();
      } catch (err) { d.querySelector('#acErr').textContent = err.message; }
    };
    openDlg(d, d.querySelector('#acPhone'));
  }

  /* ---------- profile ---------- */
  function field(id, label, value, extra) {
    return '<div><label for="' + id + '">' + esc(label) + '</label><input id="' + id + '" value="' + esc(value) + '" ' + (extra || '') + '></div>';
  }
  function choice(id, label, value, list) {
    return '<div><label for="' + id + '">' + esc(label) + '</label><select id="' + id + '"><option value="">' + esc(s('choose')) + '</option>' +
      list.map(o => '<option value="' + o[0] + '"' + (o[0] === value ? ' selected' : '') + '>' + esc(o[1]) + '</option>').join('') + '</select></div>';
  }
  function picture(kind, label) {
    const url = profile.images[kind];
    return '<div class="ac-pic"><div class="ac-pic-l">' + esc(label) + '</div>' + (url ? '<img src="' + esc(url) + '" alt="">' : '<div class="ac-pic-e" aria-hidden="true"></div>') +
      '<div class="ac-pic-b"><button type="button" class="btn ghost sm" data-take="' + kind + '">' + esc(s('take')) + '</button>' +
      '<label class="btn ghost sm">' + esc(s('upload')) + '<input type="file" accept="image/*" data-up="' + kind + '" hidden></label></div></div>';
  }
  function profileDialog() {
    const p = profile;
    let d = $('acProfile'); if (d) d.remove();
    d = node('<div class="scrim" id="acProfile" role="dialog" aria-modal="true" aria-labelledby="acProfileH"><form class="dlg wide" novalidate>' +
      '<h2 id="acProfileH">' + esc(s('profileH')) + '</h2><p>' + esc(s('profileP')) + '</p>' +
      '<div class="ac-pics">' + picture('photo', s('photo')) + picture('logo', s('logo')) + '</div>' +
      '<div class="grid">' + field('pfBiz', s('biz'), p.business_name, 'maxlength="80" required') + field('pfOwner', s('yourName'), p.owner_name, 'maxlength="60"') +
      choice('pfSector', s('sector'), p.sector, SECTORS) + choice('pfDistrict', s('district'), p.district, DISTRICTS) +
      field('pfArea', s('area'), p.area, 'maxlength="60"') + field('pfPin', s('pin'), p.pincode, 'maxlength="6" inputmode="numeric"') +
      field('pfUdyam', s('udyam'), p.udyam, 'maxlength="19" placeholder="UDYAM-KR-03-0012345"') + field('pfGstin', s('gstin'), p.gstin, 'maxlength="15"') +
      field('pfPan', s('pan'), p.pan, 'maxlength="10"') + field('pfAmount', s('amount'), p.loan_amount, 'inputmode="numeric" maxlength="10"') + '</div>' +
      field('pfPurpose', s('purpose'), p.loan_purpose, 'maxlength="120"') +
      '<div class="ac-err" id="pfErr" role="alert"></div>' +
      '<div class="row"><button type="button" class="btn danger sm" id="pfOut">' + esc(s('logout')) + '</button><span class="ac-grow"></span>' +
      '<button type="button" class="ghost" id="pfCancel">' + esc(s('close')) + '</button><button class="primary">' + esc(s('save')) + '</button></div></form></div>');
    document.body.appendChild(d);
    const q = sel => d.querySelector(sel);
    const upload = async (kind, file) => {
      const fd = new FormData(); fd.append('file', file); fd.append('kind', kind);
      try {
        const r = await form('/owner/photo', fd);
        profile.images[kind] = r.url;
        const holder = q('[data-take="' + kind + '"]').closest('.ac-pic'), old = holder.querySelector('img,.ac-pic-e'), img = new Image();
        img.src = r.url; img.alt = ''; old.replaceWith(img);
        toast(s('saved'));
        if (route === 'myfile') renderFile();
      } catch (err) { q('#pfErr').textContent = err.message; }
    };
    d.querySelectorAll('[data-up]').forEach(i => { i.onchange = () => i.files[0] && upload(i.dataset.up, i.files[0]); });
    d.querySelectorAll('[data-take]').forEach(b => { b.onclick = () => ScaiCamera.open({ scan: false, onFile: f => upload(b.dataset.take, f) }); });
    q('#pfCancel').onclick = () => closeDlg(d);
    q('#pfOut').onclick = async () => {
      try { await send('/auth/logout'); } catch (e) { return fail(e); }
      localStorage.removeItem('scai_cert'); localStorage.removeItem('scai_owner_listed');
      location.reload();
    };
    q('form').onsubmit = async e => {
      e.preventDefault();
      const v = id => q('#' + id).value;
      try {
        const r = await send('/owner/profile', { business_name: v('pfBiz'), owner_name: v('pfOwner'), sector: v('pfSector'), district: v('pfDistrict'), area: v('pfArea'), pincode: v('pfPin'),
          udyam: v('pfUdyam'), gstin: v('pfGstin'), pan: v('pfPan'), loan_amount: v('pfAmount'), loan_purpose: v('pfPurpose') });
        if (r.error) { q('#pfErr').textContent = r.error; return; }
        profile = r; paintHeader(); closeDlg(d); toast(s('saved'));
        if (route === 'myfile') renderFile();
      } catch (err) { q('#pfErr').textContent = err.message; }
    };
    openDlg(d, q('#pfBiz'));
  }


  /* ---------- what to do next, what-if, what we remember ---------- */
  const inr = n => '\u20b9' + Math.round(n).toLocaleString('en-IN');
  function nextCard(card, iq) {
    const r = iq.roadmap, todo = r.next || [];
    const nudges = (iq.nudges || []).map(n => '<p class="mf-fine">' + esc(n.text) + '</p>').join('');
    const steps = todo.length ? '<ul class="ac-list">' + todo.map(x => '<li class="todo"><span aria-hidden="true">\u25cb</span> <b>' + esc(x.title) + '</b> <span class="mf-mu">+' + x.points + ' ' + esc(s('pts')) + '</span>' +
      '<div class="mf-mu">' + esc(x.why) + (x.how ? ' ' + esc(x.how) : '') + '</div></li>').join('') + '</ul><p class="mf-fine">' + esc(r.basis || '') + '</p>' : '<p class="mf-empty">' + esc(s('nothing')) + '</p>';
    const ask = r.afford && r.afford.advice ? '<p class="mf-fine">' + esc(r.afford.advice.text) + '</p>' : '';
    const wi = '<div class="ac-wi"><label class="mf-mu" for="wiAmt">' + esc(s('wiH')) + '</label>' +
      '<div class="ac-wi-row"><input class="field" id="wiAmt" type="number" min="1000" step="1000" placeholder="' + esc(s('wiAmt')) + '"><button class="btn ghost sm" id="wiGo">' + esc(s('wiGo')) + '</button></div><div id="wiOut"></div></div>';
    const mem = (iq.timeline || []).length ? '<details class="ac-mem"><summary>' + esc(s('memH')) + '</summary>' + iq.timeline.map(t => '<div class="mf-mu">' + esc(t.key.replace(/_/g, ' ')) + ': <b>' + esc(t.value) + '</b> (' + esc(t.source) + ') <button class="btn ghost sm" data-forget="' + t.id + '">' + esc(s('forget')) + '</button></div>').join('') + '</details>' : '';
    return card(s('nextH'), '<p class="mf-fine">' + r.done + ' / ' + r.total + ' ' + esc(s('nextP')) + '</p>' + nudges + steps + ask + wi + mem);
  }
  function wireNext(root) {
    const go = $('wiGo'); if (!go) return;
    go.onclick = async () => {
      const amount = parseFloat($('wiAmt').value); const out = $('wiOut');
      if (!(amount > 0)) return;
      try {
        const w = await send('/owner/whatif', { amount });
        out.innerHTML = w.ready ? '<p class="mf-fine">' + esc(w.advice.text) + '</p><table class="ac-wi-t"><tbody>' + w.scenarios.map(x => '<tr><td>' + x.tenure + ' ' + esc(s('wiPer')) + '</td><td>' + inr(x.emi) + ' ' + esc(s('wiEmi')) +
          '</td><td>' + esc(s(x.verdict === 'meets' ? 'wiMeets' : 'wiBelow')) + '</td><td>' + esc(s('wiMax')) + ' ' + inr(x.max_affordable) + '</td></tr>').join('') + '</tbody></table>' : '<p class="mf-fine">' + esc(w.reason) + '</p>';
      } catch (e) { fail(e); }
    };
    root.querySelectorAll('[data-forget]').forEach(b => { b.onclick = () => fetch('/owner/fact/' + b.dataset.forget, { method: 'DELETE' }).then(renderFile).catch(fail); });
  }


  /* ---------- documents helper: one question at a time, "I do not have it" is always fine ---------- */
  let docReply = '', renderSeq = 0;
  const DOC_ICON = { on_file: '\u2713', have: '\u2713', not_have: '\u2013', later: '\u2026', open: '\u25cb', guided: 'i' };
  function docsBody(dv) {
    const q = dv.question;
    let h = '<p class="mf-fine">' + esc(s('docP')) + '</p>';
    if (docReply) h += '<p class="ac-say" role="status">' + esc(docReply) + '</p>';
    if (q) {
      h += '<div class="ac-ask"><p class="ac-ask-t">' + esc(q.text) + '</p><div class="ac-ask-b">';
      if (q.kind === 'entity') h += q.options.map(o => '<button class="btn ghost sm" data-doc="__entity__" data-act="' + esc(o.id) + '">' + esc(o.label) + '</button>').join('');
      else h += '<button class="btn primary sm" data-doc="' + esc(q.id) + '" data-act="have">' + esc(s('docHave')) + '</button>' +
        '<button class="btn ghost sm" data-doc="' + esc(q.id) + '" data-act="not_have">' + esc(s('docNo')) + '</button>' +
        '<button class="btn ghost sm" data-doc="' + esc(q.id) + '" data-act="later">' + esc(s('docLater')) + '</button>';
      h += '</div><button class="ac-stop" data-doc="__pause__" data-act="stop">' + esc(s('docStop')) + '</button></div>';
    } else if (dv.quiet) h += '<p class="mf-fine">' + esc(dv.quiet.text) + '</p>';
    const rows = dv.items.map(i => '<li class="ds-' + i.state + '"><span aria-hidden="true">' + (DOC_ICON[i.state] || '\u25cb') + '</span> <span><b>' + esc(i.label) + '</b> ' +
      '<span class="mf-mu">' + esc(s('ds_' + i.state)) + (i.banks_listing ? ' \u00b7 ' + i.banks_listing + ' ' + esc(s('docBanks')) : '') + '</span>' +
      (i.tip ? '<div class="mf-mu">' + esc(i.tip) + '</div>' : '') + (i.we_can_make ? '<div class="mf-mu">' + esc(s('docMake')) + '</div>' : '') + '</span></li>').join('');
    return h + '<details class="ac-mem"><summary>' + esc(s('docList')) + ' (' + dv.items.length + ')</summary><ul class="ac-list ac-docs">' + rows + '</ul><p class="mf-fine">' + esc(s('docNote')) + '</p></details>';
  }
  const docsCard = (card, dv) => card(s('docH'), '<div id="docsBody">' + docsBody(dv) + '</div>');
  function wireDocs(root) {
    const body = root.querySelector('#docsBody'); if (!body) return;
    body.querySelectorAll('[data-doc]').forEach(b => {
      b.onclick = async () => {
        body.querySelectorAll('[data-doc]').forEach(x => { x.disabled = true; });
        try {
          const r = await send('/owner/documents/answer', { doc_id: b.dataset.doc, action: b.dataset.act, lang });
          docReply = r.reply || '';
          body.innerHTML = docsBody(r.overview); wireDocs(root);     // the card answers at once; the rest of the page catches up behind it
          renderFile();
        } catch (e) { fail(e); body.querySelectorAll('[data-doc]').forEach(x => { x.disabled = false; }); }
      };
    });
  }

  /* ---------- the account's loan file ---------- */
  const when = iso => new Date(iso).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' });
  async function renderFile() {
    const root = $('myfileRoot'); if (!root || !profile) return;
    const seq = ++renderSeq;   // a slower, older render must never paint over a newer one
    let d, aa, iq = null, dv = null;
    try { [d, aa, iq, dv] = await Promise.all([api('/owner/loanfile'), api('/owner/aa'), api('/owner/intelligence').catch(() => null), api('/owner/documents?lang=' + lang).catch(() => null)]); }
    catch (e) { if (seq === renderSeq) root.innerHTML = '<p class="mf-empty">' + esc(e.message) + '</p>'; return; }
    if (seq !== renderSeq) return;
    const f = d.file, st = { comp: 'COMPUTED', doc: 'FROM DOCUMENT', own: 'STATED BY YOU' };
    const card = (title, body) => '<div class="mf-card ac-card"><h3 class="mf-sec">' + esc(title) + '</h3>' + body + '</div>';
    root.innerHTML =
      '<div class="mf-head"><div><h2 class="mf-h">' + esc(s('fileH')) + '</h2><p class="mf-sub">' + esc(s('fileP')) + '</p></div>' +
      '<button class="btn ghost" id="acEdit">' + esc(s('edit')) + '</button></div>' +
      '<div class="ac-cols"><div>' +
      '<div class="mf-card ac-card">' + (f.images.photo ? '<img class="ac-hero" src="' + esc(f.images.photo) + '" alt="">' : '') +
      '<span class="mf-tag ind">' + esc(s('indicative')) + '</span><div class="mf-trade">' + esc(f.owner) + '</div><div class="mf-loc">' + esc(f.trade + ' · ' + f.area + ', ' + f.district + ' · ' + f.id) + '</div>' +
      '<div class="mf-need"><div class="n">' + (f.need ? money(f.need) : '-') + '</div><div class="l">' + esc(f.needLabel) + '</div></div></div>' +
      card(s('figures'), f.figures.length ? f.figures.map(x => '<div class="mf-fig"><span>' + esc(x.k) + '</span><span class="mf-fv">' + esc(x.v) + '<span class="mf-st ' + x.st + '">' + st[x.st] + '</span></span></div>').join('') : '<p class="mf-empty">' + esc(s('nofig')) + '</p>') +
      card(s('sources'), f.sources.map(x => '<div class="mf-src"><div class="mf-sl"><div><div class="mf-nm">' + esc(x.name) + '</div><div class="mf-mu">' + esc(x.mu) + '</div></div></div><span class="mf-tag ind">INDICATIVE</span></div>').join('')) +
      '</div><div>' +
      (dv ? docsCard(card, dv) : '') +
      (iq ? nextCard(card, iq) : '') +
      card(s('check'), '<ul class="ac-list">' + f.checklist.map(c => '<li class="' + (c.done ? 'ok' : 'todo') + '"><span aria-hidden="true">' + (c.done ? '✓' : '○') + '</span> ' + esc(c.label) + '</li>').join('') + '</ul>') +
      card(s('listH'), '<label class="mf-sw"><input type="checkbox" id="acListed"' + (d.listed ? ' checked' : '') + '><span>' + esc(s('listC')) + '</span></label><p class="mf-fine" id="acListMsg">' + esc(s(d.listed ? 'listed' : 'unlisted')) + '</p>') +
      card(s('seal'), '<ul class="ac-list">' + d.blockers.map(b => '<li class="todo">' + esc(b) + '</li>').join('') + '</ul>') +
      card(s('aaH'), '<p class="mf-fine">' + esc(s('aaP')) + '</p>' + aa.consents.map(c => '<div class="ac-aa"><div><b>' + esc(s('st_' + c.status)) + '</b> · ' + c.months + ' ' + esc(s('months')) +
          (c.summary ? '<div class="mf-mu"><span class="mf-tag ind">' + esc(s('sim')) + '</span> ' + esc(c.summary.bank + ' ' + c.summary.account) + ' · ' + money(c.summary.avg_monthly_in) + ' ' + esc(s('perMonth')) + ' · ' + c.summary.txn_count + ' ' + esc(s('txns')) + '</div>' : '') + '</div><div class="ac-aa-b">' +
          (c.status === 'requested' ? '<button class="btn primary sm" data-aa="' + esc(c.handle) + '" data-ok="1">' + esc(s('aaOk')) + '</button><button class="btn ghost sm" data-aa="' + esc(c.handle) + '" data-ok="0">' + esc(s('aaNo')) + '</button>' : '') +
          (c.status === 'approved' ? '<button class="btn ghost sm" data-aastop="' + esc(c.handle) + '">' + esc(s('aaStop')) + '</button>' : '') + '</div></div>').join('') +
        '<button class="btn ghost sm" id="acAsk">' + esc(s('aaAsk')) + '</button>') +
      card(s('qH'), d.thread.length ? d.thread.map(m => '<div class="ac-q"><div>' + esc(m.question) + '</div><div class="mf-mu">' + esc(m.bank_id) + ' · ' + esc(when(m.asked_at)) + '</div>' +
          (m.answer ? '<div class="ac-a">' + esc(m.answer) + '</div>' : '<textarea class="field" rows="2" maxlength="800" aria-label="' + esc(s('answer')) + '"></textarea><button class="btn ghost sm" data-ans="' + esc(m.id) + '">' + esc(s('answer')) + '</button>') + '</div>').join('') : '<p class="mf-empty">' + esc(s('noq')) + '</p>') +
      card(s('accH'), d.access_log.length ? d.access_log.slice(0, 8).map(a => '<div class="mf-mu">' + esc(when(a.at)) + ' · ' + esc(a.kind) + ' · ' + esc(a.bank_id || '') + '</div>').join('') : '<p class="mf-empty">' + esc(s('noacc')) + '</p>') +
      '</div></div>';
    $('acEdit').onclick = profileDialog;
    wireNext(root);
    wireDocs(root);
    $('acListed').onchange = async e => {
      const box = e.target;
      $('acListMsg').textContent = '\u2026';   // the call can take a few seconds over the tunnel
      box.disabled = true;
      try {
        const r = await send('/owner/listing', { listed: box.checked });
        if (!r.ok) { box.checked = false; $('acListMsg').textContent = r.reason; return; }
        $('acListMsg').textContent = s(r.listed ? 'listed' : 'unlisted');
      } catch (err) { box.checked = !box.checked; fail(err); }
      finally { box.disabled = false; }
    };
    const run = (path, body) => send(path, body).then(renderFile).catch(fail);
    $('acAsk').onclick = () => run('/owner/aa/request', { months: 12 });
    root.querySelectorAll('[data-aa]').forEach(b => { b.onclick = () => run('/owner/aa/' + b.dataset.aa + '/decide', { approve: b.dataset.ok === '1' }); });
    root.querySelectorAll('[data-aastop]').forEach(b => { b.onclick = () => run('/owner/aa/' + b.dataset.aastop + '/revoke'); });
    root.querySelectorAll('[data-ans]').forEach(b => {
      b.onclick = () => { const text = b.previousElementSibling.value.trim(); if (text) run('/ownerapi/answer', { file_id: f.id, q_id: b.dataset.ans, text }); };
    });
    icons();
  }

  /* ---------- boot ---------- */
  function paintHeader() {
    const b = $('acBtn');
    b.textContent = profile ? s('account') : s('login');
    b.hidden = !allowed;
    if (profile && profile.business_name) $('bizName').textContent = profile.business_name;
  }
  function boot(me) {
    allowed = me.allowed !== false;
    profile = me.logged_in ? me.profile : null;
    if (profile) {
      window.SCAI_ACCOUNT = true;
      closeDlg($('setup'));
      $('bizBtn').onclick = profileDialog;
    }
    paintHeader();
    $('acBtn').onclick = () => (profile ? profileDialog() : loginDialog());
    if (profile) {
      if (route === 'myfile') renderFile();
      if (!profile.business_name) profileDialog();
    } else if (allowed && !sessionStorage.getItem('scai_guest')) {
      closeDlg($('setup'));
      loginDialog();
    }
  }
  const baseSetLang = window.setLang;
  window.setLang = l => { baseSetLang(l); if ($('acBtn')) paintHeader(); if (profile && route === 'myfile') renderFile(); };
  window.ScaiAccount = { renderFile };
  api('/auth/me').then(boot).catch(() => { allowed = false; paintHeader(); });
})();
