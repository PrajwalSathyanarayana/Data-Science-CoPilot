// What the chat preview says: about one report (the report page) or about all of them (My reports)

export interface ChatWords {
  title: string
  text: string
  ask: string
}

export const ABOUT_ONE: ChatWords = {
  title: 'Chat with your report',
  text: `Soon you'll be able to ask questions about this report, like "Which finding matters most?" or "Which model should I try first?", and get answers drawn from this report's own findings.`,
  ask: 'Ask about this report',
}
export const ABOUT_ALL: ChatWords = {
  title: 'Chat with your reports',
  text: "Soon you'll be able to open any of your reports and ask questions about it, and get answers drawn from that report's own findings.",
  ask: 'Ask about a report',
}
