import {request} from '../api.js';
import {actionForm} from '../controls.js';
import {el} from '../dom.js';
import {status, titleBlock} from '../widgets.js';
const BASIS = {actual: '整架实点', sample: '抽检估计', unknown: '待实点'};
const STATUS = {ready: '可接单', full: '已留满', over: '超留停接', unknown: '待实点'};

const page = {
  title: '货架卡留砖接单',
  module: '货架卡',
  caption: '货架卡 · 可留砖与领料单',
  detail: '按抽检好坏砖数、原垛孔形与湿度估计九成好砖率下限；算不出的货架等整架实点。'
};

const actions = [
  {
    name: 'record_sample',
    label: '录入抽检好坏砖',
    path: '/brick_stock/record-sample',
    fields: [
      {name: 'code', label: '抽检号', kind: 'text', initial: 'S-1'},
      {name: 'rack', label: '货架号', kind: 'text', initial: 'X-7'},
      {name: 'good', label: '好砖数', kind: 'int', initial: 30},
      {name: 'bad', label: '坏砖数', kind: 'int', initial: 6},
      {name: 'full', label: '整架实点', kind: 'bool', initial: false}
    ],
    help: '整架实点须好坏砖合计整架砖数；补抽检可随时下调额度。',
    roles: ['operator', 'reviewer'],
    success: '已写入'
  },
  {
    name: 'reserve',
    label: '接领料单留砖',
    path: '/brick_stock/reserve',
    fields: [
      {name: 'code', label: '领料单号', kind: 'text', initial: 'REQ-1'},
      {name: 'quantity', label: '领料数', kind: 'int', initial: 40},
      {name: 'racks', label: '货架范围', kind: 'json', initial: ['X-7', 'K-17']}
    ],
    help: '按接单时的额度跨架留砖；凑不齐整单不留，同号重试不重复占数。',
    roles: ['operator', 'reviewer'],
    success: '已写入'
  }
];

function cell(value) {
  if (value === null || value === undefined) return '—';
  return String(value);
}

function availabilityTable(rows) {
  if (!rows.length) return status('暂无货架卡。');
  const head = ['货架', '整架砖数', '依据', '抽检数', '好', '坏', '九成可留', '已留', '可接单', '状态'];
  const cells = row => [
    row.rack, row.pieces, BASIS[row.basis] || row.basis, row.sampled, row.good, row.bad,
    row.available, row.reserved, row.remaining, STATUS[row.status] || row.status
  ];
  const header = el('thead', {}, el('tr', {}, head.map(label => el('th', {scope: 'col'}, label))));
  const body = el('tbody', {}, rows.map(row =>
    el('tr', {}, cells(row).map(value => el('td', {}, cell(value))))));
  return el('div', {class: 'scroll'}, el('table', {}, header, body));
}

function requisitionView(rows) {
  if (!rows.length) return status('暂无领料单。');
  return el('div', {class: 'records grid'}, rows.map(row =>
    el('article', {class: 'record'}, el('h3', {}, row.code),
      el('dl', {},
        el('dt', {}, '领料数'), el('dd', {}, cell(row.quantity)),
        el('dt', {}, '接单人'), el('dd', {}, cell(row.operator)),
        el('dt', {}, '留砖'), el('dd', {}, row.reservations.map(x => x.rack + ' × ' + x.quantity).join(' · ') || '—'),
        el('dt', {}, '入账时间'), el('dd', {}, cell(row.created_at))))));
}

export const {title} = page;
export const key = 'brick_stock';

export async function render(root, role) {
  const cards = el('section', {class: 'ledger', 'aria-label': '货架卡'});
  const slips = el('section', {class: 'ledger', 'aria-label': '领料单'});
  const refresh = async () => {
    try {
      const [availability, requisitions] = await Promise.all([
        request('/brick_stock/availability'),
        request('/brick_stock/requisitions')
      ]);
      cards.replaceChildren(el('h2', {}, '货架可留砖'), availabilityTable(availability));
      slips.replaceChildren(el('h2', {}, '领料单留砖'), requisitionView(requisitions));
    } catch (error) {
      cards.replaceChildren(status(error.message, 'error'));
    }
  };
  const allowed = actions.filter(x => x.roles.includes(role));
  root.replaceChildren(titleBlock(page.module, page.title, page.detail),
    el('div', {class: 'work stack'}, cards, slips,
      allowed.length ? el('section', {class: 'actions'}, allowed.map(x => actionForm(x, refresh))) : null));
  return refresh();
}
