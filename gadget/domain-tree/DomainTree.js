/**
 * شجرة المجالات: رسم تفاعلي لشجرة المجالات ومعاجمها. اختياري.
 *
 * The module وحدة:شجرة المجالات draws the tree of domains for
 * every reader, in plain wikitext: a graph and an outline with each branch's
 * dictionaries. This script is an extra for who chooses to load it: it
 * replaces the module's graph with an interactive one (search, curved lines,
 * a branch's dictionaries in the graph itself).
 *
 * It takes its data from the module's outline, which must be on the page:
 * li[data-branch] (the branch's key; data-items, its Wikidata items) nested as
 * the tree is, .dt-name for its name, .dt-dictionaries for the list of its
 * dictionaries. It reads no other page and calls no API. If it cannot find
 * the outline, the module's graph stays.
 *
 * A port of the graph of wikitermbase.toolforge.org (domainTree.js and
 * DomainTree.jsx in backend/frontend/src): same layout, same behaviour.
 *
 * No dependency. Runs as a user script and, unchanged, as a gadget, with
 * its .css file. ES2015 syntax only.
 */
( function () {
	'use strict';

	var SVG = 'http://www.w3.org/2000/svg';
	var WIKIDATA = 'https://www.wikidata.org/wiki/';
	var FIRST = '_first';
	// Dictionaries shown on one branch before «+N».
	var LEAVES = 6;
	// The depth of the third column, the one of «الهندسة التطبيقية»: the top
	// of the tree, which fits on one screen. Folding stops there, and a search
	// keeps the tree down to it whatever it finds.
	var TOP_DEPTH = 2;

	// Layout, in pixels. Right to left: the roots on the right, one column
	// per depth, one row per leaf of what is shown.
	var ROW = 32;
	var GAP = 34; // between two columns, where the lines run
	var PAD = 16;
	var LEAF_WIDTH = 270;
	var MIN_WIDTH = 84;
	var MAX_WIDTH = 176;

	// Text as the search compares it: no diacritics, one spelling per letter.
	function foldText( text ) {
		return String( text || '' )
			.toLowerCase()
			.replace( /[\u064B-\u0652\u0640]/g, '' )
			.replace( /[\u0623\u0625\u0622]/g, '\u0627' )
			.replace( /\u0649/g, '\u064A' )
			.replace( /\u0629/g, '\u0647' );
	}

	function el( tag, className, text ) {
		var node = document.createElement( tag );
		if ( className ) {
			node.className = className;
		}
		if ( text !== undefined ) {
			node.textContent = text;
		}
		return node;
	}

	// The tree and the dictionaries, as the module's outline shows them:
	// { nodes: [{ id, name, parents, qids, dictionaries }],
	//   dictionaries: [[qid, name]] }, a branch's dictionaries being indexes
	// into the list. A branch with two parents is in the outline twice, with
	// the same content: the first one is read, the second adds a parent.
	function readOutline( outline ) {
		var nodes = new Map();
		var dictionaries = [];
		var indexOf = new Map();
		var items = outline.querySelectorAll( 'li[data-branch]' );
		Array.prototype.forEach.call( items, function ( item ) {
			var id = item.getAttribute( 'data-branch' );
			var node = nodes.get( id );
			if ( !node ) {
				var name = item.querySelector( '.dt-name' );
				node = {
					id: id,
					name: name ? name.textContent.trim() : id,
					parents: [],
					qids: ( item.getAttribute( 'data-items' ) || '' ).split( ' ' ).filter( Boolean ),
					dictionaries: []
				};
				nodes.set( id, node );
				// Its own list comes before its branches; a branch without
				// dictionaries would find the list of a branch under it.
				var list = item.querySelector( '.dt-dictionaries' );
				if ( list && list.closest( 'li[data-branch]' ) === item ) {
					Array.prototype.forEach.call( list.querySelectorAll( 'a' ), function ( link ) {
						var qid = /Q\d+$/.exec( link.getAttribute( 'href' ) || '' );
						if ( !qid ) {
							return;
						}
						if ( !indexOf.has( qid[ 0 ] ) ) {
							indexOf.set( qid[ 0 ], dictionaries.length );
							dictionaries.push( [ qid[ 0 ], link.textContent.trim() ] );
						}
						node.dictionaries.push( indexOf.get( qid[ 0 ] ) );
					} );
				}
			}
			var parent = item.parentNode.closest( 'li[data-branch]' );
			var parentId = parent && parent.getAttribute( 'data-branch' );
			if ( parentId && node.parents.indexOf( parentId ) === -1 ) {
				node.parents.push( parentId );
			}
		} );
		return { nodes: Array.from( nodes.values() ), dictionaries: dictionaries };
	}

	// The tree is a directed acyclic graph: it is laid out along each branch's
	// first parent (children), the other parents only get a dashed line (links).
	function buildIndex( data ) {
		var nodes = new Map();
		var dictionaries = data.dictionaries.map( function ( pair, id ) {
			return { id: id, qid: pair[ 0 ], name: pair[ 1 ] || pair[ 0 ] };
		} );
		var byName = function ( a, b ) {
			return dictionaries[ a ].name.localeCompare( dictionaries[ b ].name, 'ar' );
		};
		var add = function ( raw ) {
			nodes.set( raw.id, {
				id: raw.id,
				name: raw.name,
				parents: raw.parents || [],
				qids: raw.qids || [],
				dictionaries: ( raw.dictionaries || [] ).slice().sort( byName ),
				children: [],
				links: [],
				depth: 0
			} );
		};
		data.nodes.forEach( add );

		nodes.forEach( function ( node ) {
			node.parents = node.parents.filter( function ( id ) {
				return nodes.has( id );
			} );
			node.parents.forEach( function ( id, i ) {
				( i === 0 ? nodes.get( id ).children : nodes.get( id ).links ).push( node.id );
			} );
		} );
		var roots = [];
		nodes.forEach( function ( node ) {
			if ( node.parents.length === 0 ) {
				roots.push( node.id );
			}
		} );
		var setDepth = function ( id, depth ) {
			nodes.get( id ).depth = depth;
			nodes.get( id ).children.forEach( function ( child ) {
				setDepth( child, depth + 1 );
			} );
		};
		roots.forEach( function ( id ) {
			setDepth( id, 0 );
		} );

		// The dictionaries on a branch and on everything under it, through
		// every parent.
		var below = new Map();
		var dictionariesBelow = function ( id ) {
			if ( !below.has( id ) ) {
				var node = nodes.get( id );
				var all = new Set( node.dictionaries );
				below.set( id, all );
				node.children.concat( node.links ).forEach( function ( child ) {
					dictionariesBelow( child ).forEach( function ( dict ) {
						all.add( dict );
					} );
				} );
			}
			return below.get( id );
		};

		// What the search reads of a dictionary: its name, its item, and the
		// branches it sits on.
		var haystack = dictionaries.map( function ( dict ) {
			return dict.name + ' ' + dict.qid;
		} );
		nodes.forEach( function ( node ) {
			node.dictionaries.forEach( function ( id ) {
				haystack[ id ] += ' ' + node.name;
			} );
		} );

		return {
			nodes: nodes,
			roots: roots,
			dictionaries: dictionaries,
			dictionariesBelow: dictionariesBelow,
			haystack: haystack.map( foldText )
		};
	}

	// The dictionaries that have every word of the query; null when there is
	// nothing to search for.
	function matchDictionaries( index, query ) {
		var words = foldText( query ).split( /\s+/ ).filter( Boolean );
		if ( words.length === 0 ) {
			return null;
		}
		var found = new Set();
		index.haystack.forEach( function ( text, id ) {
			if ( words.every( function ( word ) {
				return text.indexOf( word ) !== -1;
			} ) ) {
				found.add( id );
			}
		} );
		return found;
	}

	// A branch, the branches above it and the branches under it, through
	// every parent: what stays bright when the branch is selected.
	function relatives( index, id ) {
		var found = new Set( [ id ] );
		var walk = function ( next ) {
			var stack = [ id ];
			while ( stack.length > 0 ) {
				next( index.nodes.get( stack.pop() ) ).forEach( function ( other ) {
					if ( !found.has( other ) ) {
						found.add( other );
						stack.push( other );
					}
				} );
			}
		};
		walk( function ( node ) {
			return node.parents;
		} );
		walk( function ( node ) {
			return node.children.concat( node.links );
		} );
		return found;
	}

	// Every branch folded from the third column on: the top of the tree on
	// one screen.
	function folded( index ) {
		var set = new Set();
		index.nodes.forEach( function ( node ) {
			if ( node.depth >= TOP_DEPTH && node.children.length > 0 ) {
				set.add( node.id );
			}
		} );
		return set;
	}

	// A branch's pill: its name at 13px plus the count and the padding.
	function pillWidth( name ) {
		return Math.min( MAX_WIDTH, Math.max( MIN_WIDTH, Math.round( name.length * 7.2 ) + 50 ) );
	}

	// options.visible(id): whether the branch shows at all.
	// options.expanded(id): whether its child branches show.
	// options.leaves(id): the dictionaries to hang on the branch, as
	//   [{ kind: 'dictionary', dict } | { kind: 'more', count }].
	// Positions: right from the graph's right edge, y of the centre.
	function layoutTree( index, options ) {
		var items = [];
		var rows = 0;
		var place = function ( id, depth ) {
			var node = index.nodes.get( id );
			var below = [];
			options.leaves( id ).forEach( function ( leaf ) {
				leaf.key = id + '/' + leaf.kind;
				leaf.depth = depth + 1;
				leaf.row = rows++;
				leaf.parent = id;
				items.push( leaf );
				below.push( leaf.row );
			} );
			var children = node.children.filter( options.visible );
			if ( options.expanded( id ) ) {
				children.forEach( function ( child ) {
					below.push( place( child, depth + 1 ) );
				} );
			}
			var row = below.length > 0 ? ( below[ 0 ] + below[ below.length - 1 ] ) / 2 : rows++;
			items.push( {
				kind: 'branch',
				key: id,
				id: id,
				node: node,
				depth: depth,
				row: row,
				parent: node.parents.length ? node.parents[ 0 ] : null,
				hidden: options.expanded( id ) ? 0 : children.length
			} );
			return row;
		};
		index.roots.filter( options.visible ).forEach( function ( id ) {
			place( id, 0 );
		} );

		// A column is as wide as its widest branch.
		var widths = [];
		items.forEach( function ( item ) {
			if ( item.kind === 'branch' ) {
				item.width = pillWidth( item.node.name );
				widths[ item.depth ] = Math.max( widths[ item.depth ] || 0, item.width );
			}
		} );
		var rights = [ PAD ];
		for ( var depth = 1; depth <= widths.length; depth++ ) {
			rights[ depth ] = rights[ depth - 1 ] + ( widths[ depth - 1 ] || MIN_WIDTH ) + GAP;
		}
		var width = 0;
		var byKey = new Map();
		items.forEach( function ( item ) {
			if ( item.kind !== 'branch' ) {
				item.width = LEAF_WIDTH;
			}
			item.right = rights[ item.depth ];
			item.y = PAD + item.row * ROW + ROW / 2;
			width = Math.max( width, item.right + item.width + PAD );
			if ( item.kind === 'branch' ) {
				byKey.set( item.id, item );
			}
		} );

		// A line leaves its parent's left edge and reaches the child's right
		// edge.
		var line = function ( from, to, kind ) {
			return { kind: kind, x1: from.right + from.width, y1: from.y, x2: to.right, y2: to.y };
		};
		var edges = [];
		items.forEach( function ( item ) {
			var parent = byKey.get( item.parent );
			if ( parent ) {
				edges.push( line( parent, item, item.kind === 'branch' ? 'child' : 'leaf' ) );
			}
			if ( item.kind === 'branch' ) {
				item.node.parents.slice( 1 ).forEach( function ( other ) {
					if ( byKey.has( other ) ) {
						edges.push( line( byKey.get( other ), item, 'link' ) );
					}
				} );
			}
		} );

		return { items: items, edges: edges, width: width, height: rows * ROW + 2 * PAD };
	}

	function toggle( set, id ) {
		if ( set.has( id ) ) {
			set.delete( id );
		} else {
			set.add( id );
		}
	}

	function createGraph( data ) {
		var index = buildIndex( data );
		var state = {
			collapsed: folded( index ),
			// Branches whose dictionaries are all shown, past LEAVES.
			unfolded: new Set(),
			selected: null,
			matches: null
		};

		var app = el( 'div', 'dg-app' );
		app.dir = 'rtl';
		var bar = el( 'div', 'dg-bar' );
		var search = el( 'input', 'dg-search' );
		search.type = 'search';
		search.placeholder = 'ابحث عن معجم في الشجرة…';
		search.setAttribute( 'aria-label', 'ابحث عن معجم في الشجرة' );
		var foldAll = el( 'button', 'dg-button', 'طيّ الفروع' );
		var unfoldAll = el( 'button', 'dg-button', 'بسط الفروع' );
		var clear = el( 'button', 'dg-button' );
		[ foldAll, unfoldAll, clear ].forEach( function ( button ) {
			button.type = 'button';
		} );
		bar.appendChild( search );
		bar.appendChild( foldAll );
		bar.appendChild( unfoldAll );
		bar.appendChild( clear );
		var canvas = el( 'div', 'dg-canvas' );
		app.appendChild( bar );
		app.appendChild( canvas );
		app.appendChild( el(
			'p',
			'dg-note',
			'الرقم عدد المعاجم في الفرع وما تحته. انقر فرعًا لعرض معاجمه. الفرع المتقطع الحدود لا معجم فيه بعد، والخط المتقطع يصل الفرع بأصل ثانٍ له.'
		) );

		var count = function ( id ) {
			var below = index.dictionariesBelow( id );
			if ( state.matches === null ) {
				return below.size;
			}
			var found = 0;
			below.forEach( function ( dict ) {
				if ( state.matches.has( dict ) ) {
					found++;
				}
			} );
			return found;
		};

		// shown: what to keep in view when the graph is wider than the page. A
		// branch id, the one just clicked: its first dictionary, or the branch
		// itself. FIRST: the first dictionary of the graph.
		var render = function ( shown ) {
			var target = null;
			var searching = state.matches !== null;
			var selected = !searching && index.nodes.has( state.selected ) ? state.selected : null;
			var focus = selected ? relatives( index, selected ) : null;
			// The selected branch and what is under it show their dictionaries.
			var open = new Set();
			if ( focus ) {
				var ancestors = new Set();
				var up = function ( id ) {
					index.nodes.get( id ).parents.forEach( function ( parent ) {
						if ( !ancestors.has( parent ) ) {
							ancestors.add( parent );
							up( parent );
						}
					} );
				};
				up( selected );
				focus.forEach( function ( id ) {
					if ( !ancestors.has( id ) ) {
						open.add( id );
					}
				} );
			}

			var layout = layoutTree( index, {
				// A search keeps the top of the tree and, further down, the
				// branches where it found something.
				visible: function ( id ) {
					return !searching || index.nodes.get( id ).depth <= TOP_DEPTH || count( id ) > 0;
				},
				// A search opens every branch it keeps, whatever was folded.
				expanded: function ( id ) {
					return searching || !state.collapsed.has( id );
				},
				leaves: function ( id ) {
					var node = index.nodes.get( id );
					var ids = [];
					if ( searching ) {
						ids = node.dictionaries.filter( function ( dict ) {
							return state.matches.has( dict );
						} );
					} else if ( open.has( id ) ) {
						ids = node.dictionaries;
					}
					var shown = state.unfolded.has( id ) ? ids : ids.slice( 0, LEAVES );
					var leaves = shown.map( function ( dict ) {
						return { kind: 'dictionary', dict: index.dictionaries[ dict ] };
					} );
					if ( shown.length < ids.length ) {
						leaves.push( { kind: 'more', count: ids.length - shown.length } );
					}
					return leaves;
				}
			} );

			foldAll.hidden = unfoldAll.hidden = searching;
			clear.hidden = !selected;
			if ( selected ) {
				clear.textContent = '✕ إلغاء اختيار «' + index.nodes.get( selected ).name + '»';
			}

			// The graph keeps its place when it is drawn again.
			var scrolled = canvas.scrollLeft;
			while ( canvas.firstChild ) {
				canvas.removeChild( canvas.firstChild );
			}
			if ( searching && state.matches.size === 0 ) {
				canvas.appendChild( el( 'p', 'dg-empty', 'لا يوجد معجم يطابق البحث.' ) );
			}

			var stage = el( 'div', 'dg-stage' );
			stage.style.width = layout.width + 'px';
			stage.style.height = layout.height + 'px';
			var svg = document.createElementNS( SVG, 'svg' );
			svg.setAttribute( 'width', layout.width );
			svg.setAttribute( 'height', layout.height );
			svg.setAttribute( 'aria-hidden', 'true' );
			var x = function ( right ) {
				return layout.width - right;
			};
			layout.edges.forEach( function ( edge ) {
				var path = document.createElementNS( SVG, 'path' );
				var middle = ( x( edge.x1 ) + x( edge.x2 ) ) / 2;
				path.setAttribute( 'd', 'M' + x( edge.x1 ) + ',' + edge.y1 + ' C' + middle + ',' + edge.y1 +
					' ' + middle + ',' + edge.y2 + ' ' + x( edge.x2 ) + ',' + edge.y2 );
				path.setAttribute( 'class', 'dg-edge dg-edge-' + edge.kind );
				svg.appendChild( path );
			} );
			stage.appendChild( svg );

			var put = function ( node, item, top ) {
				node.style.right = item.right + 'px';
				node.style.top = top + 'px';
				stage.appendChild( node );
			};
			layout.items.forEach( function ( item ) {
				if ( item.kind === 'more' ) {
					var more = el( 'button', 'dg-more', '+' + item.count + ' أخرى' );
					more.type = 'button';
					more.addEventListener( 'click', function () {
						toggle( state.unfolded, item.parent );
						render();
					} );
					put( more, item, item.y - 13 );
					return;
				}
				if ( item.kind === 'dictionary' ) {
					var leaf = el( 'a', 'dg-leaf' );
					leaf.href = WIKIDATA + item.dict.qid;
					leaf.title = item.dict.name;
					leaf.style.width = item.width + 'px';
					leaf.appendChild( el( 'span', 'dg-dot' ) );
					leaf.appendChild( el( 'span', 'dg-name', item.dict.name ) );
					put( leaf, item, item.y - 13 );
					if ( !target && ( shown === FIRST || item.parent === shown ) ) {
						target = leaf;
					}
					return;
				}

				var node = item.node;
				var total = count( item.id );
				var on = item.id === selected;
				var none = index.dictionariesBelow( item.id ).size === 0;
				// Dimmed: outside the selected branch's line or, in a search,
				// kept without a match.
				var dim = ( searching ? total === 0 : focus && !focus.has( item.id ) ) ? ' dg-dim' : '';
				var pill = el( 'button', 'dg-pill' + ( on ? ' dg-pill-on' : none ? ' dg-pill-empty' : '' ) + dim );
				pill.type = 'button';
				pill.setAttribute( 'aria-pressed', on ? 'true' : 'false' );
				pill.title = node.name + ': ' + ( none ? 'لا معجم فيه بعد' :
					total === 0 ? 'لا معجم فيه يطابق البحث' : 'عدد المعاجم ' + total );
				pill.style.width = item.width + 'px';
				pill.appendChild( el( 'span', 'dg-name', node.name ) );
				pill.appendChild( el( 'span', 'dg-count', total ) );
				pill.addEventListener( 'click', function () {
					if ( searching ) {
						return;
					}
					// Selecting a folded branch opens it: its dictionaries
					// are under its branches.
					if ( !on ) {
						state.collapsed.delete( item.id );
					}
					state.selected = on ? null : item.id;
					render( item.id );
				} );
				put( pill, item, item.y - 13 );
				// A branch's dictionaries come before it in the layout.
				if ( !target && item.id === shown ) {
					target = pill;
				}

				if ( !searching && node.children.length > 0 ) {
					var fold = el( 'button', 'dg-fold' + dim, item.hidden === 0 ? '−' : '+' + item.hidden );
					fold.type = 'button';
					fold.setAttribute( 'aria-expanded', item.hidden === 0 ? 'true' : 'false' );
					fold.setAttribute( 'aria-label', item.hidden === 0 ?
						'طيّ فروع «' + node.name + '»' :
						'بسط فروع «' + node.name + '» (' + item.hidden + ')' );
					fold.addEventListener( 'click', function () {
						toggle( state.collapsed, item.id );
						render( item.id );
					} );
					fold.style.right = ( item.right + item.width + 3 ) + 'px';
					fold.style.top = ( item.y - 8 ) + 'px';
					stage.appendChild( fold );
				}
			} );
			canvas.appendChild( stage );
			canvas.scrollLeft = scrolled;
			if ( target && target.scrollIntoView ) {
				target.scrollIntoView( { block: 'nearest', inline: 'nearest' } );
			}
		};

		search.addEventListener( 'input', function () {
			state.matches = matchDictionaries( index, search.value );
			// Right to left: back to the roots, then to what was found.
			canvas.scrollLeft = 0;
			render( state.matches ? FIRST : undefined );
		} );
		foldAll.addEventListener( 'click', function () {
			state.collapsed = folded( index );
			render();
		} );
		unfoldAll.addEventListener( 'click', function () {
			state.collapsed = new Set();
			render();
		} );
		clear.addEventListener( 'click', function () {
			state.selected = null;
			render();
		} );

		render();
		return app;
	}

	// The module's drawing gives way to the interactive one; if the outline
	// cannot be read, it stays.
	function enhance( root, outline ) {
		if ( root.getAttribute( 'data-dg-ready' ) ) {
			return;
		}
		var data = readOutline( outline );
		if ( data.nodes.length === 0 ) {
			return;
		}
		var app = createGraph( data );
		root.setAttribute( 'data-dg-ready', '1' );
		while ( root.firstChild ) {
			root.removeChild( root.firstChild );
		}
		root.appendChild( app );
	}

	function scan() {
		var outline = document.querySelector( '.domain-tree' );
		var roots = document.querySelectorAll( '.domain-graph' );
		for ( var i = 0; outline && i < roots.length; i++ ) {
			enhance( roots[ i ], outline );
		}
	}

	if ( window.mw && window.mw.hook ) {
		// Also after a preview or a visual-editor save.
		window.mw.hook( 'wikipage.content' ).add( scan );
	} else if ( document.readyState === 'loading' ) {
		document.addEventListener( 'DOMContentLoaded', scan );
	} else {
		scan();
	}
}() );
