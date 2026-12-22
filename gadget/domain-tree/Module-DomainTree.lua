-- شجرة المجالات: ترسم فروع المعرفة ومعاجم كل فرع.
--
-- من يحدّد ماذا:
--   * شكل الشجرة: القائمة النقطية في صفحة الشجرة (TREE_PAGE)، يحررها المساهمون.
--   * موضع كل معجم: خاصية «الموضوع الرئيسي» (P921) في عنصره على ويكي بيانات.
--     ينسخها ListeriaBot يوميًا إلى صفحة البيانات (DATA_PAGE)، وهذه الوحدة
--     تقرأ تلك الصفحة ولا تتصل بويكي بيانات عند العرض.
--   * لا يوضع أي معجم يدويًا، لا هنا ولا في صفحة الشجرة.
--
-- الاستعمال:
--   {{#invoke:شجرة المجالات|graph}} الرسم: فروع موصولة بخطوط، تُطوى وتُبسط.
--   {{#invoke:شجرة المجالات|tree}}  القائمة: الفروع ومعاجم كل فرع.
-- اسم الفرع في الرسم وصلة إلى معاجمه في القائمة (تُفتح عند الوصول إليها).
-- ضع الرسم والقائمة تحت عنوان واحد من المستوى الثاني: واجهة الهاتف تطوي
-- الأقسام، والوصلة لا تفتح قائمة في قسم آخر مطوي.
--
-- الرسم والقائمة نص ويكي فقط: يراهما كل قارئ، بحساب أو من دونه، وعلى الهاتف.
-- الأنماط في STYLES (TemplateStyles)، والطيّ بـmw-collapsible.
-- من أراد رسمًا تفاعليًا حمّل سكربت [[مستخدم:ForzaGreen/DomainTree.js]]، وهو
-- اختياري: يقرأ القائمة (data-branch و data-items و dt-name و dt-dictionaries)
-- ويعيد رسم الشجرة. لا شيء في الصفحة مخصص له غير هذه السمات.
-- وسائط اختيارية: tree= عنوان صفحة الشجرة، data= عنوان صفحة البيانات،
-- depth= عدد المستويات المبسوطة في الرسم عند فتح الصفحة (3).

local p = {}

local TREE_PAGE = 'ويكيبيديا:مصادر موثوق بها/معاجم وقواميس وأطالس/شجرة المجالات/الفروع'
local DATA_PAGE = 'ويكيبيديا:مصادر موثوق بها/معاجم وقواميس وأطالس/شجرة المجالات/بيانات'
local STYLES = 'وحدة:شجرة المجالات/styles.css'

local ustring = mw.ustring
local QID = '%f[%w]Q[1-9]%d*%f[%W]'
-- التشكيل (U+064B إلى U+0652) والتطويل (U+0640)
local MARKS = '[' .. ustring.char(0x64B) .. '-' .. ustring.char(0x652) .. ustring.char(0x640) .. ']'
local HAMZAS = '[' .. ustring.char(0x623, 0x625, 0x622) .. ']'
local ALEF = ustring.char(0x627)
local ARTICLE = ' ' .. ustring.char(0x627, 0x644)

local function pageText(title)
	local object = mw.title.new(title)
	return object and object:getContent() or nil
end

-- التعليقات والأمثلة المكتوبة في مقدمة الصفحة ليست من الشجرة.
local function withoutExamples(text)
	text = text:gsub('<!%-%-.-%-%->', '')
	for _, tag in ipairs({ 'pre', 'nowiki', 'syntaxhighlight', 'source' }) do
		text = text:gsub('<' .. tag .. '[^>]*>.-</' .. tag .. '%s*>', '')
	end
	return text
end

-- ما يعرّف الفرع: اسمه بلا تشكيل ولا «ال» ولا همزات، فالاسم المكتوب تحت
-- أصلين فرع واحد له أصلان.
local function nodeKey(label)
	local text = ustring.gsub(label, MARKS, '')
	text = ustring.gsub(text, '[%p%c]', ' ')
	text = ustring.gsub(' ' .. text, ARTICLE, ' ')
	text = ustring.gsub(text, HAMZAS, ALEF)
	text = ustring.gsub(text, '%s+', ' ')
	return ustring.lower(mw.text.trim(text))
end

-- نص الويكي كما يقرؤه القارئ: نص الوصلات، بلا قوالب ولا وسوم.
local function plain(text)
	text = text:gsub('%[%[[^%]|]*|([^%]]*)%]%]', '%1'):gsub('%[%[([^%]]*)%]%]', '%1')
	local previous
	repeat
		previous = text
		text = text:gsub('{{[^{}]*}}', '')
	until previous == text
	text = text:gsub('<[^>]*>', ''):gsub("'''", ''):gsub("''", '')
	-- ما يبقى بعد حذف العناصر: «()» أو «(، )»
	text = ustring.gsub(text, '%([%s،,؛;]*%)', '')
	return mw.text.trim((text:gsub('%s+', ' ')))
end

local function addUnique(list, value)
	for _, existing in ipairs(list) do
		if existing == value then
			return
		end
	end
	list[#list + 1] = value
end

local function isAncestor(nodes, ancestor, key, seen)
	if key == ancestor then
		return true
	end
	seen = seen or {}
	if seen[key] then
		return false
	end
	seen[key] = true
	for _, parent in ipairs(nodes[key].parents) do
		if isAncestor(nodes, ancestor, parent, seen) then
			return true
		end
	end
	return false
end

-- يقرأ القائمة النقطية: كل سطر يبدأ بنجمة فرع، وعدد النجمات مستواه.
local function parseTree(text)
	local nodes, order, path = {}, {}, {}
	for line in (withoutExamples(text) .. '\n'):gmatch('(.-)\r?\n') do
		local stars, content = line:match('^(%*+)%s*(.-)%s*$')
		-- السطر الذي ليس فيه إلا وصلة إلى عنصر معجمٌ وُضع يدويًا: يُتجاهل.
		local byHand = content and (content:match('^%[%[%s*:?%s*[dD]%s*:%s*Q%d') or content:match('^{{%s*استشهاد[ _]بويكي[ _]بيانات'))
		if stars and content ~= '' and not byHand then
			local qids = {}
			for qid in content:gmatch(QID) do
				addUnique(qids, qid)
			end
			local label = plain((content:gsub(QID, '')))
			local key = nodeKey(label)
			if key ~= '' then
				local node = nodes[key]
				if not node then
					node = { key = key, label = label, qids = {}, parents = {}, children = {}, dictionaries = {} }
					nodes[key] = node
					order[#order + 1] = node
				end
				for _, qid in ipairs(qids) do
					addUnique(node.qids, qid)
				end
				local depth = #stars
				while #path > 0 and path[#path].depth >= depth do
					path[#path] = nil
				end
				local parent = path[#path] and path[#path].key
				-- فرع تحت نفسه: يُتجاهل هذا الموضع.
				if parent and not isAncestor(nodes, key, parent) then
					addUnique(node.parents, parent)
					addUnique(nodes[parent].children, key)
				end
				path[#path + 1] = { depth = depth, key = key }
			end
		end
	end
	return nodes, order
end

-- يقرأ السطور التي يكتبها ListeriaBot: qid و name و subject لكل معجم.
local function parseData(text)
	local dictionaries, byQid = {}, {}
	for block in text:gmatch('{{([^{}]*)}}') do
		local qid = block:match('|%s*qid%s*=%s*(Q%d+)')
		if qid then
			local entry = byQid[qid]
			if not entry then
				local name = block:match('|%s*name%s*=[ \t]*([^\n]*)') or ''
				name = mw.text.trim((name:gsub('<br%s*/?>.*', '')))
				entry = { qid = qid, name = name ~= '' and name or qid, subjects = {} }
				byQid[qid] = entry
				dictionaries[#dictionaries + 1] = entry
			end
			for subject in (block:match('|%s*subject%s*=[ \t]*([^\n]*)') or ''):gmatch('Q%d+') do
				addUnique(entry.subjects, subject)
			end
		end
	end
	return dictionaries
end

-- يضع كل معجم على الفروع التي تحمل عنصر موضوعه الرئيسي.
local function place(order, dictionaries)
	local bySubject, unplaced = {}, {}
	for _, node in ipairs(order) do
		for _, qid in ipairs(node.qids) do
			bySubject[qid] = bySubject[qid] or {}
			addUnique(bySubject[qid], node)
		end
	end
	for _, dictionary in ipairs(dictionaries) do
		local placed = false
		for _, subject in ipairs(dictionary.subjects) do
			for _, node in ipairs(bySubject[subject] or {}) do
				addUnique(node.dictionaries, dictionary)
				placed = true
			end
		end
		if not placed then
			unplaced[#unplaced + 1] = dictionary
		end
	end
	return unplaced
end

-- المعاجم المختلفة في الفرع وكل ما تحته.
local function below(nodes, node)
	if not node.below then
		local set = {}
		for _, dictionary in ipairs(node.dictionaries) do
			set[dictionary.qid] = true
		end
		for _, child in ipairs(node.children) do
			for qid in pairs(below(nodes, nodes[child])) do
				set[qid] = true
			end
		end
		node.below, node.total = set, 0
		for _ in pairs(set) do
			node.total = node.total + 1
		end
	end
	return node.below
end

local SUBTLE = 'color:var(--color-subtle,#54595d)'
local LINK = 'cursor:pointer;color:var(--color-progressive,#36c)'

local function styles(frame)
	return (frame or mw.getCurrentFrame()):extensionTag('templatestyles', '', { src = STYLES })
end

-- anchor: معرّف القائمة الذي تصل إليه وصلة الفرع في الرسم؛ الوصول إليه يفتحها.
local function dictionaryList(parent, dictionaries, id, anchor)
	table.sort(dictionaries, function(a, b)
		return a.name < b.name
	end)
	parent:tag('span')
		:addClass('mw-customtoggle-' .. id)
		:attr('style', LINK .. ';font-size:90%;white-space:nowrap')
		:wikitext('المعاجم (' .. #dictionaries .. ')&nbsp;▾')
	local list = parent:tag('div')
		:addClass('mw-collapsible mw-collapsed')
		:attr('id', 'mw-customcollapsible-' .. id)
		:tag('div')
		:addClass('mw-collapsible-content')
		:tag('ol')
		:addClass('dt-dictionaries')
		:attr('id', anchor)
	for _, dictionary in ipairs(dictionaries) do
		list:tag('li'):wikitext('[[d:' .. dictionary.qid .. '|' .. mw.text.nowiki(dictionary.name) .. ']]')
	end
end

local function renderNode(nodes, node, parent, state)
	local item = parent:tag('li')
		:attr('data-branch', node.key)
		:attr('data-items', #node.qids > 0 and table.concat(node.qids, ' ') or nil)
	-- موضع الفرع الذي تصل إليه وصلات الرسم: أول ظهور له.
	local first = not state.anchored[node.key]
	if first then
		state.anchored[node.key] = true
		item:attr('id', node.anchor)
	end
	local total = node.total
	local name = item:tag('span'):addClass('dt-name')
	if total > 0 then
		name:attr('style', 'font-weight:bold')
	else
		name:attr('style', SUBTLE)
	end
	name:wikitext(node.label)
	if total > 0 and #node.children > 0 then
		item:wikitext(' '):tag('span'):attr('style', SUBTLE):attr('title', 'عدد المعاجم في الفرع وما تحته'):wikitext('(' .. total .. ')')
	end
	if #node.qids > 0 then
		local items = {}
		for _, qid in ipairs(node.qids) do
			items[#items + 1] = '[[d:' .. qid .. '|' .. qid .. ']]'
		end
		item:wikitext(' '):tag('small'):attr('title', 'عنصر الفرع في ويكي بيانات: قيمة «الموضوع الرئيسي» لمعاجمه'):wikitext(table.concat(items, '، '))
	end
	if #node.dictionaries > 0 then
		state.id = state.id + 1
		item:wikitext(' ')
		dictionaryList(item, node.dictionaries, 'domaintree-' .. state.id, first and node.listAnchor or nil)
	end
	if #node.children > 0 then
		local list = item:tag('ul')
		for _, child in ipairs(node.children) do
			renderNode(nodes, nodes[child], list, state)
		end
	end
end

-- الرسم: كل فرع حبّة، وأبناؤه في عمود بجانبه تصلهم به خطوط. لا SVG ولا
-- جافاسكربت في نص الويكي: الخطوط حدود عناصر فارغة (dt-stub و dt-elbow)،
-- والطيّ بـmw-collapsible. زر الطيّ داخل العنصر المطوي (mw-collapsible-toggle)
-- لتتبدل أصنافه مع حالته، فيظهر «−» أو «+ عدد الفروع المطوية».
local function graphNode(nodes, node, parent, depth, state)
	local row = parent:tag('div'):addClass('dt-row')
	local pill = row:tag('span'):addClass('dt-pill')
	if node.total > 0 then
		-- إلى معاجم الفرع إن كانت له معاجم، وإلا إلى موضعه في القائمة.
		local target = #node.dictionaries > 0 and node.listAnchor or node.anchor
		pill:wikitext('[[#' .. target .. '|' .. node.label .. ']] ')
			:tag('small'):attr('title', 'عدد المعاجم في الفرع وما تحته'):wikitext(node.total)
	else
		pill:addClass('dt-pill-empty'):wikitext(node.label)
	end
	local count = #node.children
	if count == 0 then
		return
	end
	local block = row:tag('div'):addClass('dt-sub mw-collapsible')
	if depth >= state.depth then
		block:addClass('mw-collapsed')
	end
	local toggle = block:tag('span')
		:addClass('mw-collapsible-toggle dt-fold')
		:attr('title', 'طيّ الفروع التابعة أو بسطها')
	toggle:tag('span'):addClass('dt-minus'):wikitext('−')
	toggle:tag('span'):addClass('dt-plus'):wikitext('+' .. count)
	local inner = block:tag('div'):addClass('mw-collapsible-content'):tag('div'):addClass('dt-kids')
	inner:tag('div'):addClass('dt-stub')
	local column = inner:tag('div')
	for index, child in ipairs(node.children) do
		local line = column:tag('div'):addClass('dt-line')
		-- نصفان: الخط العمودي يبدأ من منتصف أول ابن وينتهي عند منتصف آخر ابن.
		local position = count == 1 and 'only' or index == 1 and 'first' or index == count and 'last' or 'mid'
		local elbow = line:tag('div'):addClass('dt-elbow dt-' .. position)
		elbow:tag('div')
		elbow:tag('div')
		graphNode(nodes, nodes[child], line, depth + 1, state)
	end
end

-- يقرأ الصفحتين ويضع المعاجم على الفروع. يعيد nil ورسالة خطأ إن غابت الشجرة.
local function load(args)
	local treeTitle = args.tree or TREE_PAGE
	local dataTitle = args.data or DATA_PAGE
	local treeText = pageText(treeTitle)
	if not treeText then
		return nil, '<strong class="error">شجرة المجالات: الصفحة «' .. treeTitle .. '» غير موجودة.</strong>'
	end
	local nodes, order = parseTree(treeText)
	local dictionaries = parseData(pageText(dataTitle) or '')
	local unplaced = place(order, dictionaries)
	local withDictionaries = 0
	for _, node in ipairs(order) do
		below(nodes, node)
		local name = node.label:gsub(' ', '_')
		node.anchor = 'فرع-' .. name
		node.listAnchor = 'معاجم-' .. name
		if #node.dictionaries > 0 then
			withDictionaries = withDictionaries + 1
		end
	end
	return {
		nodes = nodes,
		order = order,
		dictionaries = dictionaries,
		unplaced = unplaced,
		withDictionaries = withDictionaries,
		dataTitle = dataTitle,
	}
end

function p._graph(args, frame)
	local tree, problem = load(args)
	if not tree then
		return problem
	end
	local state = { id = 0, depth = tonumber(args.depth) or 3 }
	local root = mw.html.create('div')
		:addClass('domain-graph')
	for _, node in ipairs(tree.order) do
		if #node.parents == 0 then
			graphNode(tree.nodes, node, root, 1, state)
		end
	end
	return styles(frame) .. tostring(root)
end

function p.graph(frame)
	return p._graph(frame.args, frame)
end

function p._tree(args, frame)
	local tree, problem = load(args)
	if not tree then
		return problem
	end
	local nodes, order, dictionaries, unplaced = tree.nodes, tree.order, tree.dictionaries, tree.unplaced
	local dataTitle, withDictionaries = tree.dataTitle, tree.withDictionaries

	local root = mw.html.create('div'):addClass('domain-tree')
	local updated = ''
	if frame then
		updated = frame:preprocess('{{#time:j F Y|{{REVISIONTIMESTAMP:' .. dataTitle .. '}}}}')
	end
	root:tag('p'):attr('style', SUBTLE .. ';font-size:90%'):wikitext(
		#dictionaries .. ' معجمًا في ' .. withDictionaries .. ' فرعًا من ' .. #order
			.. '. الفرع الرمادي لا معجم فيه بعد.'
			.. (updated ~= '' and (' آخر تحديث للبيانات من ويكي بيانات: ' .. updated .. '.') or '')
	)

	local state = { id = 0, anchored = {} }
	local list = root:tag('ul')
	for _, node in ipairs(order) do
		if #node.parents == 0 then
			renderNode(nodes, node, list, state)
		end
	end
	if #unplaced > 0 then
		local item = list:tag('li'):attr('data-branch', '_unplaced')
		item:tag('span'):addClass('dt-name'):attr('style', 'font-weight:bold'):wikitext('غير مصنّف')
		item:wikitext(' ')
		dictionaryList(item, unplaced, 'domaintree-unplaced')
	end
	return styles(frame) .. tostring(root)
end

function p.tree(frame)
	return p._tree(frame.args, frame)
end

return p
