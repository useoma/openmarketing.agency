const texts = {
  offline: 'The first start needs the internet. Check your connection, then try again.',
  space: 'Your disk is full. The app needs 3 GB of free space. Make some room, then try again.',
};
window.oma.onState(({ why }) => { if (texts[why]) document.getElementById('text').textContent = texts[why]; });
document.getElementById('retry').addEventListener('click', ({ currentTarget }) => { currentTarget.disabled = true; window.oma.retry(); });
