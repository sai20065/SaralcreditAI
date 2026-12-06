export interface VOLine {
  id: string;
  text: string;
  part: 1 | 2;
  seq: number;
  shot: number;
}

export const voLines: VOLine[] = [
  // Part 1 — The Invisible Engine
  { id: 'seq01_shot01', text: 'If you build a startup, there are angel investors. If you grow a corporation, there\'s an IPO.', part: 1, seq: 1, shot: 1 },
  { id: 'seq01_shot02', text: 'But if you are one of India\'s sixty-three million small businesses...', part: 1, seq: 1, shot: 2 },

  { id: 'seq02_shot01', text: 'Nobody is coming. No venture capitalist. No angel. No IPO. Just a loan application, and a prayer. Sixty-three million businesses. Thirty percent of India\'s GDP. One hundred and ten million jobs. And almost no way to raise money to grow.', part: 1, seq: 2, shot: 1 },

  { id: 'seq03_shot01', text: 'The average small business spends thirty-three days chasing a single loan. Thirty-three days away from the shop.', part: 1, seq: 3, shot: 1 },
  { id: 'seq03_shot02', text: 'Many pay an agent eight to twenty-five thousand rupees to fill forms they cannot read.', part: 1, seq: 3, shot: 2 },
  { id: 'seq03_shot03', text: 'Seventy-three percent are rejected. And forty-five percent never apply at all, because they already know the system was not built for them.', part: 1, seq: 3, shot: 3 },
  { id: 'seq03_shot04', text: 'This is not a paperwork problem. The loan Kavitha did not get was for two more machines, and three more jobs that were never created.', part: 1, seq: 3, shot: 4 },

  { id: 'seq04_shot01', text: 'It is not that the money doesn\'t exist. MUDRA alone has sanctioned twenty-seven lakh crore rupees. The problem is five walls between the owner and the bank.', part: 1, seq: 4, shot: 1 },

  { id: 'seq05_shot01', text: 'Digital lenders gave loans, not understanding, at twenty-four to thirty-six percent. Neobanks served the top five percent. English only, urban, salaried. Government portals put two hundred schemes behind two hundred forms. In English.', part: 1, seq: 5, shot: 1 },
  { id: 'seq05_shot02', text: 'None of them ever sat down with Kavitha.', part: 1, seq: 5, shot: 2 },

  { id: 'seq06_shot01', text: 'Startups have venture capital.', part: 1, seq: 6, shot: 1 },
  { id: 'seq06_shot02', text: 'Corporations have the stock market.', part: 1, seq: 6, shot: 2 },
  { id: 'seq06_shot03', text: 'What do sixty-three million small businesses have?', part: 1, seq: 6, shot: 3 },

  // Part 2 — The Bridge
  { id: 'seq07_shot01', text: 'SaralcreditAI is thirty-six agents, four AI models, and one rule: the AI proposes, code verifies. No number is invented. No claim ships without a cited clause.', part: 2, seq: 7, shot: 1 },

  { id: 'seq08_shot01', text: 'Kavitha speaks Kannada. So does her app. She photographs a bill, and the model reads it, not once, but three times. It keeps only what all three reads agree on, and flags what they don\'t.', part: 2, seq: 8, shot: 1 },

  { id: 'seq09_shot01', text: 'Four hundred and ninety-two scheme clauses from fifteen government schemes. Every answer names the official clause it rests on. And when the model tries to answer without one, watch.', part: 2, seq: 9, shot: 1 },

  { id: 'seq10_shot01', text: 'Ten kinds of document. Every figure computed in code, never written by the model. Each one sealed with a cryptographic hash. The bank scans the code and knows nothing was changed.', part: 2, seq: 10, shot: 1 },

  { id: 'seq11_shot01', text: 'Close the month the way a chartered accountant would. The auditor finds duplicates, missing invoices, tax mismatches. But it never approves. That is the owner\'s job, with a one-time code. And nothing is filed for real.', part: 2, seq: 11, shot: 1 },

  { id: 'seq12_shot01', text: 'Shannon entropy on her customer mix. Bootstrap confidence intervals on her margins. Benford\'s Law on her books. The same mathematics used to measure risk on Wall Street, applied to a tailor\'s ledger, with every uncertainty shown.', part: 2, seq: 12, shot: 1 },

  { id: 'seq13_shot01', text: 'The bank gets a sealed file where every number says where it came from. The owner gets a guide that reads the portal page and tells her what to do next, without ever touching a password. Five walls. One bridge.', part: 2, seq: 13, shot: 1 },

  { id: 'seq14_shot01', text: 'We didn\'t build a lender.', part: 2, seq: 14, shot: 1 },
  { id: 'seq14_shot02', text: 'We built a translator.', part: 2, seq: 14, shot: 2 },
];

export interface ShotTiming {
  file: string;
  duration: number;
  durationFrames: number;
  text: string;
}

export type VOTimings = Record<string, ShotTiming>;
