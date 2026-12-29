export const agents = [
  {
    id: "general",
    number: "01",
    name: "General",
    description: "Coordinates requests, plans work, and delegates tasks to the right specialists.",
    skills: ["Task planning", "Agent coordination", "General assistance"],
  },
  {
    id: "creative_studio",
    number: "02",
    name: "Creative Studio",
    description: "Creates content, researches topics, generates visuals, and produces documents.",
    skills: ["Content creation", "Web research", "Image and video generation"],
  },
  {
    id: "coding",
    number: "03",
    name: "Coding",
    description: "Designs, builds, debugs, tests, and packages complete software projects.",
    skills: ["Full-stack development", "Debugging and testing", "Builds and deliverables"],
  },
  {
    id: "social_media",
    number: "04",
    name: "Gmail",
    description: "Connects to Gmail, analyzes inbox conversations, prepares replies, and manages email workflows.",
    skills: ["Inbox intelligence", "AI-assisted replies", "Email automation"],
  },

  {
    id: "automation",
    number: "06",
    name: "Automation",
    description: "Builds repeatable processes and coordinates scheduled workflows.",
    skills: ["Workflow planning", "Scheduling", "Process automation"],
  },
] as const;

