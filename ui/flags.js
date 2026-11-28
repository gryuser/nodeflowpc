/* Offline inline SVG country flags (viewBox 0 0 36 24) + ISO auto-detection for PortRouter */
(function (global) {
  "use strict";

  const KEYWORD_TO_ISO = [
    ["US", ["usa", "сша", "united states", "america", "америк", "carolina", "oregon", "iowa", "virginia", "us-east", "us-west", "us-central", "new york", "dallas", "los angeles"]],
    ["SE", ["sweden", "швеци", "stockholm", "стокгольм", "europe-north2", "swe"]],
    ["TW", ["taiwan", "тайван", "taipei", "asia-east1", "twn"]],
    ["DE", ["germany", "германи", "frankfurt", "berlin", "munich", "europe-west3", "deu"]],
    ["NL", ["netherlands", "нидерланд", "holland", "amsterdam", "europe-west4", "nld"]],
    ["FI", ["finland", "финлянди", "helsinki", "europe-north1", "fin"]],
    ["GB", ["uk", "britain", "london", "великобритани", "england", "англи", "united kingdom", "gbr"]],
    ["FR", ["france", "франци", "paris", "париж", "fra"]],
    ["JP", ["japan", "япони", "tokyo", "токио", "osaka", "jpn"]],
    ["SG", ["singapore", "сингапур", "sgp"]],
    ["HK", ["hong kong", "hongkong", "гонконг", "hkg"]],
    ["TR", ["turkey", "турци", "istanbul", "стамбул", "tur"]],
    ["PL", ["poland", "польш", "warsaw", "варшав", "europe-central2", "pol"]],
    ["CH", ["switzerland", "швейцари", "zurich", "цюрих", "geneva", "che"]],
    ["AT", ["austria", "австри", "vienna", "вена", "aut"]],
    ["NO", ["norway", "норвеги", "oslo", "осло", "nor"]],
    ["CA", ["canada", "канад", "toronto", "montreal", "vancouver", "can"]],
    ["KR", ["korea", "коре", "seoul", "сеул", "kor"]],
    ["KZ", ["kazakhstan", "казахстан", "almaty", "astana", "kaz"]],
    ["LV", ["latvia", "латви", "riga", "рига", "lva"]],
    ["EE", ["estonia", "эстони", "tallinn", "таллин", "est"]],
    ["LT", ["lithuania", "литв", "vilnius", "вильнюс", "ltu"]],
    ["CZ", ["czech", "чехи", "prague", "прага", "cze"]],
    ["ES", ["spain", "испани", "madrid", "barcelona", "esp"]],
    ["IT", ["italy", "итали", "milan", "rome", "ita"]],
    ["IE", ["ireland", "ирланди", "dublin", "irl"]],
    ["RO", ["romania", "румыни", "bucharest", "rou"]],
    ["BG", ["bulgaria", "болгари", "sofia", "bgr"]],
    ["BE", ["belgium", "бельги", "brussels", "bel"]],
    ["DK", ["denmark", "дани", "copenhagen", "dnk"]],
    ["AE", ["uae", "dubai", "дуба", "оаэ", "emirates", "are"]],
    ["IL", ["israel", "израил", "tel aviv", "isr"]],
    ["RU", ["russia", "росси", "moscow", "москв", "spb", "rus"]],
    ["UA", ["ukraine", "украин", "kyiv", "kiev", "ukr"]],
    ["AU", ["australia", "австрали", "sydney", "melbourne", "aus"]],
    ["IN", ["india", "инди", "mumbai", "delhi", "ind"]],
    ["BR", ["brazil", "бразили", "sao paulo", "bra"]],
    ["GE", ["georgia", "грузи", "tbilisi", "тбилиси", "geo"]],
    ["AM", ["armenia", "армени", "yerevan", "ереван", "arm"]],
    ["MD", ["moldova", "молдов", "chisinau", "mda"]],
  ];

  function extractEmojiIso(text) {
    if (!text) return null;
    const cps = Array.from(String(text));
    for (let i = 0; i < cps.length - 1; i++) {
      const a = cps[i].codePointAt(0);
      const b = cps[i + 1].codePointAt(0);
      if (a >= 0x1f1e6 && a <= 0x1f1ff && b >= 0x1f1e6 && b <= 0x1f1ff) {
        return String.fromCharCode(65 + (a - 0x1f1e6), 65 + (b - 0x1f1e6));
      }
    }
    return null;
  }

  function detectCountryCode(profile) {
    if (!profile) return null;
    const name = String(profile.name || "");
    const fromEmoji = extractEmojiIso(name);
    if (fromEmoji) return fromEmoji;

    const cc =
      (profile.last_check && profile.last_check.country_code) ||
      profile.last_country ||
      "";
    if (typeof cc === "string" && /^[A-Za-z]{2}$/.test(cc.trim())) {
      return cc.trim().toUpperCase();
    }

    const haystack = `${name} ${profile.match_key || ""}`.toLowerCase();
    for (const [iso, words] of KEYWORD_TO_ISO) {
      for (const w of words) {
        if (haystack.includes(w)) return iso;
      }
    }
    return null;
  }

  function stripLeadingFlagEmoji(name) {
    const raw = String(name || "").trim();
    if (!raw) return "";
    // Remove one or more leading Regional Indicator emoji flag pairs + trailing spaces
    const stripped = raw.replace(/^(?:[\u{1F1E6}-\u{1F1FF}]{2}\s*)+/u, "").trim();
    return stripped || raw;
  }

  function hTri(c1, c2, c3) {
    return `<rect width="36" height="8" y="0" fill="${c1}"/><rect width="36" height="8" y="8" fill="${c2}"/><rect width="36" height="8" y="16" fill="${c3}"/>`;
  }

  function vTri(c1, c2, c3) {
    return `<rect width="12" height="24" x="0" fill="${c1}"/><rect width="12" height="24" x="12" fill="${c2}"/><rect width="12" height="24" x="24" fill="${c3}"/>`;
  }

  const FLAGS = {
    US: () => {
      let stripes = "";
      for (let i = 0; i < 13; i++) {
        stripes += `<rect width="36" height="${(24 / 13).toFixed(2)}" y="${((i * 24) / 13).toFixed(2)}" fill="${i % 2 === 0 ? "#B22234" : "#FFFFFF"}"/>`;
      }
      let stars = "";
      for (let r = 0; r < 3; r++) {
        for (let c = 0; c < 4; c++) {
          stars += `<circle cx="${2.4 + c * 3.4}" cy="${2.4 + r * 4}" r="0.85" fill="#FFFFFF"/>`;
        }
      }
      return `${stripes}<rect width="15.5" height="12.9" fill="#3C3B6E"/>${stars}`;
    },
    SE: () =>
      `<rect width="36" height="24" fill="#006AA7"/>` +
      `<rect x="10" width="4.5" height="24" fill="#FECC02"/>` +
      `<rect y="9.75" width="36" height="4.5" fill="#FECC02"/>`,
    TW: () => {
      // Crimson field, blue canton, crisp 12-ray white sun
      let rays = "";
      const cx = 9, cy = 6;
      for (let i = 0; i < 12; i++) {
        const a = (i * Math.PI) / 6;
        const x1 = cx + Math.cos(a) * 4.3;
        const y1 = cy + Math.sin(a) * 4.3;
        const x2 = cx + Math.cos(a - 0.22) * 2.2;
        const y2 = cy + Math.sin(a - 0.22) * 2.2;
        const x3 = cx + Math.cos(a + 0.22) * 2.2;
        const y3 = cy + Math.sin(a + 0.22) * 2.2;
        rays += `<polygon points="${x1.toFixed(1)},${y1.toFixed(1)} ${x2.toFixed(1)},${y2.toFixed(1)} ${x3.toFixed(1)},${y3.toFixed(1)}" fill="#FFFFFF"/>`;
      }
      return (
        `<rect width="36" height="24" fill="#FE0000"/>` +
        `<rect width="18" height="12" fill="#000095"/>` +
        `${rays}<circle cx="${cx}" cy="${cy}" r="2.3" fill="#000095"/><circle cx="${cx}" cy="${cy}" r="1.9" fill="#FFFFFF"/>`
      );
    },
    DE: () => hTri("#111111", "#DD0000", "#FFCE00"),
    NL: () => hTri("#AE1C28", "#FFFFFF", "#21468B"),
    FI: () =>
      `<rect width="36" height="24" fill="#FFFFFF"/>` +
      `<rect x="10" width="5.5" height="24" fill="#003580"/>` +
      `<rect y="9.25" width="36" height="5.5" fill="#003580"/>`,
    GB: () =>
      `<rect width="36" height="24" fill="#012169"/>` +
      `<path d="M0,0 L36,24 M36,0 L0,24" stroke="#FFFFFF" stroke-width="5"/>` +
      `<path d="M0,0 L36,24 M36,0 L0,24" stroke="#C8102E" stroke-width="2.4"/>` +
      `<rect x="14.5" width="7" height="24" fill="#FFFFFF"/><rect y="8.5" width="36" height="7" fill="#FFFFFF"/>` +
      `<rect x="16" width="4" height="24" fill="#C8102E"/><rect y="10" width="36" height="4" fill="#C8102E"/>`,
    FR: () => vTri("#0055A4", "#FFFFFF", "#EF4135"),
    JP: () => `<rect width="36" height="24" fill="#FFFFFF"/><circle cx="18" cy="12" r="6.8" fill="#BC002D"/>`,
    SG: () =>
      `<rect width="36" height="12" fill="#EF3340"/><rect y="12" width="36" height="12" fill="#FFFFFF"/>` +
      `<circle cx="9.2" cy="6" r="4.1" fill="#FFFFFF"/><circle cx="10.8" cy="6" r="3.6" fill="#EF3340"/>` +
      `<circle cx="13.5" cy="4" r="0.7" fill="#FFFFFF"/><circle cx="15.3" cy="5.5" r="0.7" fill="#FFFFFF"/>` +
      `<circle cx="14.6" cy="7.8" r="0.7" fill="#FFFFFF"/><circle cx="12.3" cy="7.8" r="0.7" fill="#FFFFFF"/>` +
      `<circle cx="11.7" cy="5.5" r="0.7" fill="#FFFFFF"/>`,
    HK: () =>
      `<rect width="36" height="24" fill="#DE2910"/>` +
      `<circle cx="18" cy="12" r="5.2" fill="none" stroke="#FFFFFF" stroke-width="1.6" stroke-dasharray="3.2 2.4"/>` +
      `<circle cx="18" cy="12" r="2.2" fill="#FFFFFF"/>`,
    TR: () =>
      `<rect width="36" height="24" fill="#E30A17"/>` +
      `<circle cx="14.5" cy="12" r="6" fill="#FFFFFF"/><circle cx="16.2" cy="12" r="4.8" fill="#E30A17"/>` +
      `<polygon points="22.8,9.2 23.6,11.3 25.8,11.3 24,12.6 24.7,14.8 22.8,13.5 21,14.8 21.7,12.6 19.9,11.3 22.1,11.3" fill="#FFFFFF"/>`,
    PL: () => `<rect width="36" height="12" fill="#FFFFFF"/><rect y="12" width="36" height="12" fill="#DC143C"/>`,
    CH: () =>
      `<rect width="36" height="24" fill="#D52B1E"/>` +
      `<rect x="15.5" y="4.5" width="5" height="15" fill="#FFFFFF"/>` +
      `<rect x="10.5" y="9.5" width="15" height="5" fill="#FFFFFF"/>`,
    AT: () => hTri("#ED2939", "#FFFFFF", "#ED2939"),
    NO: () =>
      `<rect width="36" height="24" fill="#BA0C2F"/>` +
      `<rect x="9.5" width="6.5" height="24" fill="#FFFFFF"/><rect y="8.75" width="36" height="6.5" fill="#FFFFFF"/>` +
      `<rect x="11" width="3.5" height="24" fill="#00205B"/><rect y="10.25" width="36" height="3.5" fill="#00205B"/>`,
    DK: () =>
      `<rect width="36" height="24" fill="#C60C30"/>` +
      `<rect x="10.5" width="4" height="24" fill="#FFFFFF"/><rect y="10" width="36" height="4" fill="#FFFFFF"/>`,
    CA: () =>
      `<rect width="9" height="24" fill="#D80621"/><rect x="9" width="18" height="24" fill="#FFFFFF"/><rect x="27" width="9" height="24" fill="#D80621"/>` +
      `<polygon points="18,5 19.5,9 22.5,8.5 20.8,11.5 23,13 19.5,14 19,17.5 18.4,17.5 18.4,19.5 17.6,19.5 17.6,17.5 17,17.5 16.5,14 13,13 15.2,11.5 13.5,8.5 16.5,9" fill="#D80621"/>`,
    KR: () =>
      `<rect width="36" height="24" fill="#FFFFFF"/>` +
      `<path d="M18,6 A6,6 0 0,1 18,18 A3,3 0 0,1 18,12 A3,3 0 0,0 18,6 Z" fill="#CD2E3A"/>` +
      `<path d="M18,18 A6,6 0 0,1 18,6 A3,3 0 0,1 18,12 A3,3 0 0,0 18,18 Z" fill="#0047A0"/>` +
      `<g stroke="#111111" stroke-width="1.2"><line x1="6" y1="6" x2="9.5" y2="3.5"/><line x1="26.5" y1="3.5" x2="30" y2="6"/><line x1="6" y1="18" x2="9.5" y2="20.5"/><line x1="26.5" y1="20.5" x2="30" y2="18"/></g>`,
    CZ: () =>
      `<rect width="36" height="12" fill="#FFFFFF"/><rect y="12" width="36" height="12" fill="#D7141A"/>` +
      `<polygon points="0,0 17,12 0,24" fill="#11457E"/>`,
    ES: () =>
      `<rect width="36" height="6" fill="#AA151B"/><rect y="6" width="36" height="12" fill="#F1BF00"/><rect y="18" width="36" height="6" fill="#AA151B"/>` +
      `<rect x="8.5" y="9" width="4.2" height="6" rx="1" fill="#AA151B"/>`,
    IT: () => vTri("#009246", "#FFFFFF", "#CE2B37"),
    IE: () => vTri("#169B62", "#FFFFFF", "#FF883E"),
    RO: () => vTri("#002B7F", "#FCD116", "#CE1126"),
    BE: () => vTri("#111111", "#FDDA24", "#EF3340"),
    BG: () => hTri("#FFFFFF", "#00966E", "#D62612"),
    EE: () => hTri("#0072CE", "#111111", "#FFFFFF"),
    LV: () => `<rect width="36" height="24" fill="#9E3039"/><rect y="9.5" width="36" height="5" fill="#FFFFFF"/>`,
    LT: () => hTri("#FDB913", "#006A44", "#C1272D"),
    UA: () => `<rect width="36" height="12" fill="#005BBB"/><rect y="12" width="36" height="12" fill="#FFD500"/>`,
    RU: () => hTri("#FFFFFF", "#0039A6", "#D52B1E"),
    KZ: () =>
      `<rect width="36" height="24" fill="#00AFCA"/>` +
      `<circle cx="19" cy="11" r="4.2" fill="#FEC50C"/>` +
      `<path d="M13,16 Q19,13.5 25,16 Q19,17.5 13,16 Z" fill="#FEC50C"/>` +
      `<rect x="2" y="2" width="2" height="20" fill="#FEC50C" opacity="0.9"/>`,
    AE: () =>
      `<rect width="9.5" height="24" fill="#FF0000"/>` +
      `<rect x="9.5" y="0" width="26.5" height="8" fill="#00732F"/>` +
      `<rect x="9.5" y="8" width="26.5" height="8" fill="#FFFFFF"/>` +
      `<rect x="9.5" y="16" width="26.5" height="8" fill="#111111"/>`,
    IL: () =>
      `<rect width="36" height="24" fill="#FFFFFF"/>` +
      `<rect y="2.5" width="36" height="3" fill="#0038B8"/><rect y="18.5" width="36" height="3" fill="#0038B8"/>` +
      `<polygon points="18,7.4 22,14.3 14,14.3" fill="none" stroke="#0038B8" stroke-width="1.3"/>` +
      `<polygon points="18,16.6 22,9.7 14,9.7" fill="none" stroke="#0038B8" stroke-width="1.3"/>`,
    AU: () =>
      `<rect width="36" height="24" fill="#00008B"/>` +
      `<rect width="18" height="12" fill="#012169"/>` +
      `<path d="M0,0 L18,12 M18,0 L0,12" stroke="#FFFFFF" stroke-width="2.4"/>` +
      `<rect x="7.5" width="3" height="12" fill="#FFFFFF"/><rect y="4.5" width="18" height="3" fill="#FFFFFF"/>` +
      `<rect x="8.2" width="1.6" height="12" fill="#C8102E"/><rect y="5.2" width="18" height="1.6" fill="#C8102E"/>` +
      `<circle cx="9" cy="18" r="2.1" fill="#FFFFFF"/><circle cx="27" cy="7" r="1.2" fill="#FFFFFF"/>` +
      `<circle cx="30" cy="12" r="1.2" fill="#FFFFFF"/><circle cx="24" cy="13" r="1.2" fill="#FFFFFF"/><circle cx="27" cy="18" r="1.5" fill="#FFFFFF"/>`,
    IN: () =>
      `${hTri("#FF9933", "#FFFFFF", "#138808")}` +
      `<circle cx="18" cy="12" r="3" fill="none" stroke="#000080" stroke-width="1.1"/><circle cx="18" cy="12" r="0.7" fill="#000080"/>`,
    BR: () =>
      `<rect width="36" height="24" fill="#009C3B"/>` +
      `<polygon points="18,3 32,12 18,21 4,12" fill="#FFDF00"/>` +
      `<circle cx="18" cy="12" r="4.8" fill="#002776"/>` +
      `<path d="M13.5,11 Q18,10 22.5,13" fill="none" stroke="#FFFFFF" stroke-width="1.2"/>`,
    GE: () =>
      `<rect width="36" height="24" fill="#FFFFFF"/>` +
      `<rect x="15.5" width="5" height="24" fill="#FF0000"/><rect y="9.5" width="36" height="5" fill="#FF0000"/>` +
      `<g fill="#FF0000">` +
      `<rect x="7" y="3" width="1.6" height="4.5"/><rect x="5.5" y="4.5" width="4.6" height="1.6"/>` +
      `<rect x="27.4" y="3" width="1.6" height="4.5"/><rect x="25.9" y="4.5" width="4.6" height="1.6"/>` +
      `<rect x="7" y="16.5" width="1.6" height="4.5"/><rect x="5.5" y="18" width="4.6" height="1.6"/>` +
      `<rect x="27.4" y="16.5" width="1.6" height="4.5"/><rect x="25.9" y="18" width="4.6" height="1.6"/>` +
      `</g>`,
    AM: () => hTri("#D90012", "#0033A0", "#F2A800"),
    MD: () =>
      `${vTri("#0046AE", "#FFD200", "#CC092F")}` +
      `<rect x="15.8" y="8.5" width="4.4" height="7" rx="1" fill="#8B4513"/>`,
  };

  function getFlagSvg(code) {
    const iso = code ? String(code).trim().toUpperCase() : "";
    if (iso && FLAGS[iso]) {
      return `<svg viewBox="0 0 36 24" width="34" height="24" xmlns="http://www.w3.org/2000/svg" style="display:block;">${FLAGS[iso]()}</svg>`;
    }
    if (iso && /^[A-Z]{2}$/.test(iso)) {
      return (
        `<svg viewBox="0 0 36 24" width="34" height="24" xmlns="http://www.w3.org/2000/svg" style="display:block;">` +
        `<rect width="36" height="24" fill="#1e3a5f"/>` +
        `<text x="18" y="16" text-anchor="middle" fill="#bae6fd" font-family="Segoe UI, sans-serif" font-size="11" font-weight="700">${iso}</text>` +
        `</svg>`
      );
    }
    // Generic globe badge
    return (
      `<svg viewBox="0 0 36 24" width="34" height="24" xmlns="http://www.w3.org/2000/svg" style="display:block;">` +
      `<rect width="36" height="24" fill="#1e293b"/>` +
      `<circle cx="18" cy="12" r="7.5" fill="none" stroke="#38bdf8" stroke-width="1.5"/>` +
      `<ellipse cx="18" cy="12" rx="3.8" ry="7.5" fill="none" stroke="#38bdf8" stroke-width="1.2"/>` +
      `<line x1="10.5" y1="12" x2="25.5" y2="12" stroke="#38bdf8" stroke-width="1.2"/>` +
      `</svg>`
    );
  }

  global.PortRouterFlags = {
    detectCountryCode,
    stripLeadingFlagEmoji,
    getFlagSvg,
    supportedCodes: Object.keys(FLAGS),
  };
})(window);
