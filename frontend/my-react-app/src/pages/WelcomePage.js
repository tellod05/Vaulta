import React from 'react';
import { Link, useOutletContext } from 'react-router-dom';

const baseOptions = [
  {
    title: 'Chat',
    description: 'Ask questions about uploaded workplace documents.',
    to: '/chat',
  },
  {
    title: 'Smart Notes',
    description: 'Save notes, checklists, reminders, and turn ideas into action items.',
    to: '/notes',
  },
  {
    title: 'Email',
    description: 'Draft and send Gmail messages from the app.',
    to: '/email',
  },
  {
    title: 'Google',
    description: 'Connect your Google account and check access.',
    to: '/integrations/google',
  },
  {
    title: 'Calendar',
    description: 'Create Google Calendar events quickly.',
    to: '/calendar',
  },
  {
    title: 'Sheets',
    description: 'Edit Google Sheets using natural language.',
    to: '/sheets',
  },
];

const roleOptions = [
  {
    title: 'Documents',
    description: 'Upload files for the assistant to search.',
    to: '/documents',
    roles: ['admin', 'manager', 'auditor'],
  },
  {
    title: 'Approval requests',
    description: 'Review pending workplace actions.',
    to: '/approvals',
    roles: ['admin', 'manager', 'auditor'],
  },
  {
    title: 'Audit logs',
    description: 'Review recent app activity.',
    to: '/audit',
    roles: ['admin', 'auditor'],
  },
];

export function WelcomePage() {
  const { me } = useOutletContext() || {};
  const visibleRoleOptions = roleOptions.filter((option) => me && option.roles.includes(me.role));
  const options = [...baseOptions, ...visibleRoleOptions];

  return (
    <div className="welcomePage">
      <section className="welcomeHero">
        <p className="eyebrow">Welcome to Vaulta</p>
        <h1>Your secure space to think, organize, and get things done.</h1>
        <p>
          Choose a workspace tool below. 
        </p>
      </section>

      <section className="optionGrid" aria-label="Vaulta tools">
        {options.map((option, index) => (
          <Link key={option.to} className="optionCard" style={{ '--card-index': index }} to={option.to}>
            <span className="optionArrow">Open</span>
            <h3>{option.title}</h3>
            <p>{option.description}</p>
          </Link>
        ))}
      </section>
    </div>
  );
}
