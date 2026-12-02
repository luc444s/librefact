<?php
declare(strict_types=1);
namespace Librefact\GreenterAdapter\DebitNote;
use Greenter\Xml\Builder\NoteBuilder;
use Librefact\GreenterAdapter\Domain\EmitDocumentRequest;
final class DebitNoteXmlGenerator {
    /** @param array<string,mixed> $reference */
    public function generate(EmitDocumentRequest $request,array $reference):string{return (new NoteBuilder())->build((new DebitNoteMapper())->map($request,$reference))??'';}
}
