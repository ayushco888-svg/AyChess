// Shared profile pictures for players that are not from a Chess.com/Lichess account.
export type AvatarKind = 'you' | 'computer' | 'white-rook' | 'black-rook' | 'account';

export const AVATAR_SRC: Record<Exclude<AvatarKind, 'account'>, string> = {
  you: '/branding/avatar-you.svg',
  computer: '/branding/avatar-computer.svg',
  'white-rook': '/branding/avatar-white-rook.svg',
  'black-rook': '/branding/avatar-black-rook.svg',
};
