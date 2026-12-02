export interface DomainConfig {
  appName: string;
  endUserLabel: string;
  operatorLabel: string;
  knowledgeBaseLabel: string;
  categories: string[];
  enableCategoryFilter: boolean;
  defaultVectorBackend: string;
  defaultConfidenceThreshold: number;
  enableStreamingFallback: boolean;
  suggestedPrompts: string[];
  emptyChatTitle: string;
  emptyChatSubtitle: string;
}

export const domainConfig: DomainConfig = {
  appName: 'School-RAG',
  endUserLabel: 'Student',
  operatorLabel: 'Instructor',
  knowledgeBaseLabel: 'Course Materials',
  categories: ['Admissions', 'Fees & Aid', 'Curriculum', 'Academic Calendar'],
  enableCategoryFilter: true,
  defaultVectorBackend: 'pgvector',
  defaultConfidenceThreshold: 0.7,
  enableStreamingFallback: true,
  suggestedPrompts: [
    'What are the application deadlines for Fall admissions?',
    'How do I apply for tuition assistance or scholarships?',
    'What core courses are required in the first semester?',
    'When does the add/drop period end on the academic calendar?',
  ],
  emptyChatTitle: 'Ask about School-RAG',
  emptyChatSubtitle:
    'Search across Admissions, Fees & Aid, Curriculum, and Academic Calendar.',
};

