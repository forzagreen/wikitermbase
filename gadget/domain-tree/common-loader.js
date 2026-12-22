// شجرة المجالات: الرسم التفاعلي (اختياري)، يُحمَّل حيث يوجد رسم الوحدة فقط.
mw.hook( 'wikipage.content' ).add( function ( $content ) {
	if ( !window.domainTreeLoaded && $content.find( '.domain-graph' ).length ) {
		window.domainTreeLoaded = true;
		mw.loader.load( '//ar.wikipedia.org/w/index.php?action=raw&ctype=text/css&title=User:ForzaGreen/DomainTree.css', 'text/css' );
		mw.loader.load( '//ar.wikipedia.org/w/index.php?action=raw&ctype=text/javascript&title=User:ForzaGreen/DomainTree.js' );
	}
} );
