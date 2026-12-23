import { resultMatchesCommentOrTicket } from './FailedTestcaseAnalysis';

const row = (tickets, comments, id = 't1') => ({
  testcase_id: id,
  jira_tickets: tickets,
  comments,
});

describe('resultMatchesCommentOrTicket', () => {
  const eng = row(['ENG-123455'], 'unrelated');
  const other = row(['ENG-999'], 'flake on setup');

  test('blank query keeps every row', () => {
    expect(resultMatchesCommentOrTicket(eng, '  ,  ')).toBe(true);
    expect(resultMatchesCommentOrTicket(other, '')).toBe(true);
  });

  test('one ticket matches that row only', () => {
    expect(resultMatchesCommentOrTicket(eng, 'eng-123455')).toBe(true);
    expect(resultMatchesCommentOrTicket(other, 'eng-123455')).toBe(false);
  });

  test('comma-separated tickets match any of them', () => {
    const query = ' ENG-123455, ENG-999 , ';
    expect(resultMatchesCommentOrTicket(eng, query)).toBe(true);
    expect(resultMatchesCommentOrTicket(other, query)).toBe(true);
    expect(resultMatchesCommentOrTicket(row(['DIAL-1'], ''), query)).toBe(false);
  });

  test('a comment term still matches', () => {
    expect(resultMatchesCommentOrTicket(other, 'flake')).toBe(true);
    expect(resultMatchesCommentOrTicket(eng, 'flake, ENG-123455')).toBe(true);
  });

  test('an edited comment replaces the saved comment', () => {
    expect(resultMatchesCommentOrTicket(eng, 'rerun', { t1: 'needs rerun' })).toBe(true);
    expect(resultMatchesCommentOrTicket(eng, 'unrelated', { t1: 'needs rerun' })).toBe(false);
  });

  test('missing tickets do not throw', () => {
    expect(resultMatchesCommentOrTicket({ comments: '' }, 'ENG-1')).toBe(false);
  });
});
